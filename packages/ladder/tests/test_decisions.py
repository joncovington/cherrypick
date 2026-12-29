"""decisions: a session's log, whether the loop saw every minute, and the buys skipped, paper and live."""

import json
from datetime import datetime

import pytest
from cherrypick.core import clock
from test_day import _refusal, _tick
from test_held import LIVE, _arm, _lot
from test_sold import _sell

from cherrypick.ladder import cli, day, decisions, live_db, orders, paper_loop

TODAY = "2026-11-25"
BEFORE = "2026-11-24"
STAMP = "{d}T{t}:00-05:00"


@pytest.fixture
def now(monkeypatch):
    def at(hhmm: str, on: str = TODAY):
        when = datetime.fromisoformat(f"{on}T{hhmm}:00").replace(tzinfo=clock.ET)
        monkeypatch.setattr(clock, "now_et", lambda: when)
        monkeypatch.setattr(clock, "today_iso", lambda: on)

    at("14:40")
    return at


@pytest.fixture
def cfg(config, tmp_path):
    return {
        **config,
        "names": {"TQQQ": {}, "SOXL": {"max_open_lots": 2}},
        "arms": {**config["arms"], "live-shadow": {"follows_live": True}},
        "live": LIVE,
        "stream_cache": str(tmp_path / "none.db"),
    }


@pytest.fixture
def live(tmp_path):
    return live_db.connect(str(tmp_path / "live_trades.db"))


@pytest.fixture(autouse=True)
def no_cache(monkeypatch, now):
    monkeypatch.setattr(day.provider, "reference_close", lambda *a: None)
    monkeypatch.setattr(paper_loop.provider, "day_close", lambda *a: None)


def _checks(conn, d, spans, *, phase="live", status="ok"):
    """One check a minute over each (from, to) given, both ends included."""
    for a, b in spans:
        at = datetime.fromisoformat(f"{d}T{a}:00").replace(tzinfo=clock.ET).timestamp()
        end = datetime.fromisoformat(f"{d}T{b}:00").replace(tzinfo=clock.ET).timestamp()
        while at <= end:
            conn.execute(
                "INSERT INTO ladder_loop_iterations (ran_at, session_date, phase, status) "
                "VALUES (?, ?, ?, ?)",
                (at, d, phase, status),
            )
            at += 60
    conn.commit()


def _buy(conn, d, n, price, *, placed="08:15", state="live", final=0, cancelled=None, filled=None, qty=5):
    cid = orders.buy_id("SOXL", d, n, qty, price)

    def ts(t):
        return None if t is None else STAMP.format(d=d, t=t)

    conn.execute(
        "INSERT INTO ladder_orders (client_id, side, symbol, shares, limit_price, state, final, placed_at, "
        "placed_session, cancel_requested_at, ended_session, filled_at, updated_at) "
        "VALUES (?, 'buy', 'SOXL', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (cid, qty, price, state, final, ts(placed), d, ts(cancelled), d if final else None, ts(filled), None),
    )
    conn.commit()
    return cid


def _note(conn, d, mode, reason, *, first, last=None, n=1, why=None, symbol="SOXL"):
    detail = {"reason": why} if why else None
    _refusal(
        conn,
        d,
        "session",
        reason,
        n=n,
        first=first,
        last=last or first,
        symbol=symbol,
        mode=mode,
        detail=detail,
    )


def _reached(ledger, d=BEFORE, *, at="11:00", bid=36.9, ref=40.0):
    """SOXL falls through 37.20, the first step under 40.00, at `at`, and is above it otherwise."""
    _tick(ledger, d, "09:00", 39.0, symbol="SOXL", ref=ref)
    _tick(ledger, d, at, bid, symbol="SOXL", ref=ref)
    _tick(ledger, d, "12:30", 38.0, symbol="SOXL", ref=ref)


def _began(live, d="2026-11-23"):
    """Live's first order, on a quiet day before the ones a test reads."""
    _buy(live, d, 1, 30.0, state="cancelled", final=1, cancelled="20:00")


def _skips(cfg, live, ledger, d=BEFORE):
    return decisions.live_decisions(cfg, live, ledger, d)["skips"]


# --------------------------------------------------------------------------- live: skipped buys
def test_a_step_the_price_reached_with_no_lot_is_a_skipped_buy(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _reached(ledger)
    got = _skips(cfg, live, ledger)
    assert [(s["date"], s["symbol"], s["at"], s["step"], s["price"]) for s in got] == [
        (BEFORE, "SOXL", "11:00", 1, 37.2)
    ]
    assert got[0]["low"] == 36.92 and got[0]["why"] == "not_recorded"


def test_a_step_with_its_lot_is_not_skipped_and_the_next_one_is_looked_at(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _lot(live, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 5, 37.2, BEFORE)
    _reached(ledger)
    assert _skips(cfg, live, ledger) == []
    _tick(ledger, BEFORE, "13:00", 34.0, symbol="SOXL", ref=40.0)
    assert [(s["step"], s["price"], s["at"]) for s in _skips(cfg, live, ledger)] == [(2, 34.59, "13:00")]


def test_a_price_outside_lives_hours_reaches_nothing(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _reached(ledger, at="08:10")
    assert _skips(cfg, live, ledger) == []


def test_two_steps_missed_on_one_day_count_once(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _reached(ledger, bid=30.0)
    assert [s["step"] for s in _skips(cfg, live, ledger)] == [1]


def test_only_a_day_live_could_buy_on_counts(live, ledger, cfg):
    _began(live)
    for d in ("2026-11-20", "2026-11-23", BEFORE):
        _reached(ledger, d)
    _checks(live, "2026-11-20", [("08:15", "19:59")])  # before live's first order
    _checks(live, "2026-11-23", [("08:15", "19:59")], phase="dry_run")
    _checks(live, BEFORE, [("08:15", "19:59")], phase="reconcile")
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)
    assert (got["since"], got["skips"], got["skip_sessions"]) == ("2026-11-23", [], 0)
    assert got["idle_sessions"] == ["2026-11-23", BEFORE]


def test_a_half_day_is_never_a_session_to_skip_in(live, ledger, cfg, now):
    _began(live)
    half = "2026-11-27"
    now("14:40", half)
    _checks(live, half, [("08:15", "14:40")])
    _reached(ledger, half)
    got = decisions.live_decisions(cfg, live, ledger, half)
    assert got["half_day"] is True and got["skips"] == [] and half not in got["idle_sessions"]


def test_a_step_reached_minutes_ago_waits_for_its_fill_to_land(live, ledger, cfg, now):
    _began(live)
    _checks(live, TODAY, [("08:15", "14:40")])
    _reached(ledger, TODAY, at="14:38")
    assert _skips(cfg, live, ledger, TODAY) == []
    now("14:44")
    assert len(_skips(cfg, live, ledger, TODAY)) == 1


# --------------------------------------------------------------------------- live: why
def test_a_buy_that_rested_and_did_not_fill_is_the_reason_whatever_else_was_noted(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _buy(live, BEFORE, 1, 37.2, state="cancelled", final=1, cancelled="20:00")
    _note(live, BEFORE, "blocked", "name_cap_full", first="08:15", last="19:59", n=700)
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "resting"


def test_an_order_cancelled_before_the_price_came_was_not_resting(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _buy(live, BEFORE, 1, 37.2, state="cancelled", final=1, cancelled="10:00")
    _note(live, BEFORE, "blocked", "drawdown_breaker", first="10:00", last="12:00", n=120, symbol="-")
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "drawdown_breaker"


def test_an_order_placed_again_under_its_id_rested_in_both_stretches(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    cid = _buy(live, BEFORE, 1, 37.2, placed="14:00", state="cancelled", final=1, cancelled="20:00")
    _note(live, BEFORE, "order", f"place buy SOXL {cid}", first="08:15", last="14:00", n=2, why="level 1")
    _note(live, BEFORE, "order", f"cancel buy SOXL {cid}", first="11:30", last="20:00", n=2, why="blocked")
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "resting"
    ledger.execute("DELETE FROM ladder_snapshots")
    _reached(ledger, at="12:00")
    assert _skips(cfg, live, ledger)[0]["why"] == "not_recorded"


@pytest.mark.parametrize(
    ("phase", "status", "why"),
    [
        ("sweep_failed", "skipped", "broker_unread"),
        ("live", "skipped", "broker_unread"),
        ("reconcile", "ok", "not_armed"),
    ],
)
def test_the_check_at_that_minute_says_why_it_planned_nothing(live, ledger, cfg, phase, status, why):
    _began(live)
    _checks(live, BEFORE, [("08:15", "10:50"), ("11:10", "19:59")])
    _checks(live, BEFORE, [("10:51", "11:09")], phase=phase, status=status)
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == why


def test_no_check_near_the_minute_is_its_own_reason(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "10:50"), ("11:10", "19:59")])
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "no_check"


def test_the_lot_cap_is_the_reason_only_when_nothing_else_was_noted(live, ledger, cfg):
    """Live notes its cap on every check, wherever the price is."""
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "name_cap_full", first="08:15", last="19:59", n=700)
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "name_cap_full"
    _note(
        live,
        BEFORE,
        "blocked",
        "settled_cash_short (needs 186, settled 12)",
        first="08:15",
        last="19:59",
        n=700,
    )
    assert _skips(cfg, live, ledger)[0]["why"] == "settled_cash_short"


# --------------------------------------------------------------------------- live: orders, log, watching
def test_each_order_ends_one_way_and_none_is_left_out(live, ledger, cfg):
    def cancel(cid, why, mode="order", tail=""):
        _note(live, BEFORE, mode, f"cancel buy SOXL {cid}{tail}", first="16:00", why=why)

    done = {"state": "cancelled", "final": 1, "cancelled": "16:00"}
    want = {
        "filled": _buy(live, BEFORE, 1, 37.2, state="filled", final=1, filled="10:12"),
        "resting": _buy(live, BEFORE, 2, 34.59),
        "day_end": _buy(live, BEFORE, 3, 32.17, **done),
        "stopped": _buy(live, BEFORE, 4, 29.92, **done),
        "replaced": _buy(live, BEFORE, 5, 27.83, **done),
        "cancel_refused": _buy(live, BEFORE, 6, 25.88, **{**done, "state": "expired"}),
        "broker": _buy(live, BEFORE, 7, 24.07, state="expired", final=1),
        "part_filled": _buy(live, BEFORE, 8, 22.39, **done),
        "other": _buy(live, BEFORE, 9, 20.82, **done),
    }
    cancel(want["day_end"], "after_disarm_at")
    cancel(want["stopped"], "blocked")
    cancel(want["replaced"], "terms_changed")
    cancel(want["cancel_refused"], "after_disarm_at", "refused", " failed")
    live.execute("UPDATE ladder_orders SET filled_shares = 2 WHERE client_id = ?", (want["part_filled"],))
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)["orders"]
    assert {o["end"]: o["step"] for o in got} == {k: n for n, k in enumerate(want, 1)}
    assert len(got) == len(want)


def test_the_log_folds_orders_sent_together_and_marks_the_daily_notes(live, ledger, cfg):
    _began(live)
    ids = [_buy(live, BEFORE, n, p) for n, p in ((1, 37.2), (2, 34.59))]
    for cid, p in zip(ids, ("level 1 at 37.20", "level 2 at 34.59"), strict=True):
        _note(live, BEFORE, "order", f"place buy SOXL {cid}", first="08:15", why=p)
    _lot(live, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 5, 37.2, BEFORE)
    _sell(live, f"session:SOXL:{BEFORE}:1", 38.69, BEFORE)
    _note(live, BEFORE, "blocked", "name_cap_full", first="08:15", last="19:59", n=700)
    _note(live, BEFORE, "blocked", "drawdown_breaker", first="16:00", last="16:30", n=30, symbol="-")
    _note(live, BEFORE, "alert", "cash_unreadable: the account's cash", first="16:40", symbol="-")
    log = decisions.live_decisions(cfg, live, ledger, BEFORE)["log"]
    assert [(e["at"], e["kind"], e["code"], e["routine"]) for e in log] == [
        ("08:15", "place", "level", False),
        ("08:15", "no_buy", "name_cap_full", True),
        ("10:00", "bought", None, False),
        ("15:00", "sold", "target_gain", False),
        ("16:00", "no_buy", "drawdown_breaker", False),
        ("16:40", "alert", "cash_unreadable", False),
    ]
    assert (log[0]["orders"], log[0]["prices"]) == (2, [37.2, 34.59])
    assert log[2]["value"] == -186.0 and log[3]["value"] == round(5 * 1.49 - 0.02, 2)


def test_a_days_minutes_are_those_nothing_was_missed_in(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "11:01"), ("11:09", "13:30"), ("13:40", "19:59")])
    _checks(live, BEFORE, [("11:02", "11:08")], phase="sweep_failed", status="skipped")
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert [(g["from"], g["to"], g["kind"], g["minutes"]) for g in w["gaps"]] == [
        ("11:02", "11:09", "broker_unread", 7),
        ("13:31", "13:40", "no_check", 9),
    ]
    assert (w["minutes"], w["full"]) == (705, 705 - 16)


def test_checks_that_drift_past_a_minute_are_not_a_gap(live, ledger, cfg):
    for i in range(0, 705 * 60, 95):
        at = datetime.fromisoformat(f"{BEFORE}T08:15:00").replace(tzinfo=clock.ET).timestamp() + i
        live.execute(
            "INSERT INTO ladder_loop_iterations (ran_at, session_date, phase, status) "
            "VALUES (?, ?, 'live', 'ok')",
            (at, BEFORE),
        )
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]["gaps"] == []


def test_a_day_with_no_check_is_all_gap_and_today_stops_at_now(live, ledger, cfg):
    _began(live)
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert (w["full"], [g["kind"] for g in w["gaps"]]) == (0, ["no_check"])
    _checks(live, TODAY, [("08:15", "14:39")])
    w = decisions.live_decisions(cfg, live, ledger, TODAY)["watch"]
    assert (w["to"], w["minutes"], w["full"]) == ("14:40", 385, 385)


def test_a_broker_it_could_not_read_is_a_stretch_only_when_noted_on_nearly_every_check(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "positions_unreadable", first="17:20", last="17:59", n=39)
    _note(live, BEFORE, "blocked", "cash_unreadable", first="10:00", last="12:00", n=3)
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert [(g["from"], g["to"], g["kind"]) for g in w["gaps"]] == [
        ("10:00", "10:01", "cash_unreadable"),
        ("12:00", "12:01", "cash_unreadable"),
        ("17:20", "18:00", "positions_unreadable"),
    ]
    assert w["scattered"] == [
        {"from": "10:00", "to": "12:01", "kind": "cash_unreadable", "symbol": None, "checks": 3}
    ]
    assert w["full"] == 705 - 42


def test_a_lane_is_when_orders_rested_joined_across_steps(live, ledger, cfg):
    _buy(live, BEFORE, 1, 37.2, state="filled", final=1, filled="10:12")
    _buy(live, BEFORE, 2, 34.59, placed="10:12", state="cancelled", final=1, cancelled="16:00")
    _buy(live, BEFORE, 3, 32.17, placed="18:47")
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert [(x["side"], x["spans"], x["fills"]) for x in w["lanes"]] == [
        ("buy", [["08:15", "16:00"], ["18:47", "20:00"]], ["10:12"])
    ]


def test_live_needs_papers_prices(live, cfg):
    got = decisions.live_decisions(cfg, live, None)
    assert got["ok"] is False and "paper ledger" in got["error"]


# --------------------------------------------------------------------------- paper
def test_an_arms_skipped_buys_are_the_journals_once_a_fund_a_day(ledger, cfg):
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL", ref=40.0)
    _refusal(ledger, BEFORE, "session", "name_cap_full", symbol="SOXL", detail={"level": 34.59, "held": 3})
    _refusal(ledger, BEFORE, "session", "arm_cap_full", symbol="SOXL", first="12:00", detail={"level": 34.59})
    _refusal(ledger, BEFORE, "session", "arm_cap_full", detail={"level": 74.4})
    _refusal(ledger, BEFORE, "once", "no_fresh_quote")
    _refusal(ledger, "2026-11-27", "session", "name_cap_full", detail={"level": 1.0})  # a half day
    got = decisions.paper_decisions(cfg, ledger, BEFORE)
    a = _arm(got, "session")
    assert {k: v for k, v in a["skips"].items() if v} == {"name_cap_full": 1, "arm_cap_full": 1}
    assert sum(_arm(got, "once")["skips"].values()) == 0
    assert got["skipped"] == 2
    assert (a["steps"]["SOXL"]["state"], a["steps"]["SOXL"]["price"]) == ("skipped", 34.59)


def test_an_arms_step_says_what_happened_there(ledger, cfg):
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL", ref=40.0)
    _tick(ledger, BEFORE, "10:00", 78.0, symbol="TQQQ", ref=80.0)
    _lot(ledger, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 20, 37.2, BEFORE)
    a = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "session")["steps"]
    assert (a["SOXL"]["state"], a["SOXL"]["price"], a["SOXL"]["held"], a["SOXL"]["cap"]) == (
        "bought",
        37.2,
        1,
        2,
    )
    assert (a["TQQQ"]["state"], a["TQQQ"]["price"], a["TQQQ"]["held"]) == ("waiting", 74.4, 0)
    twin = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "live-shadow")["steps"]
    assert twin["TQQQ"]["state"] == "not_traded"


def test_an_arms_log_has_its_lots_and_its_reasons_in_order(ledger, cfg):
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL", ref=40.0)
    _lot(ledger, "a", "session", "SOXL", 20, 37.2, BEFORE)
    _sell(ledger, "a", 38.69, BEFORE)
    _refusal(
        ledger, BEFORE, "session", "name_cap_full", first="11:00", symbol="SOXL", detail={"level": 34.59}
    )
    _refusal(ledger, BEFORE, "session", "no_fresh_quote", first="08:20")
    _lot(ledger, "b", "once", "SOXL", 20, 37.2, BEFORE)
    log = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "session")["log"]
    assert [(e["at"], e["kind"], e["code"], e["routine"]) for e in log] == [
        ("08:20", "no_buy", "no_fresh_quote", True),
        ("10:00", "bought", None, False),
        ("11:00", "no_buy", "name_cap_full", False),
        ("15:00", "sold", "target_gain", False),
    ]


def test_paper_counts_a_minute_only_with_a_quote_for_every_fund(ledger, cfg):
    _checks(ledger, BEFORE, [("08:15", "19:59")], phase="session")
    for h in range(8, 20):
        for m in range(60):
            t = f"{h:02d}:{m:02d}"
            if t >= "08:15":
                _tick(ledger, BEFORE, t, 37.0, symbol="SOXL")
                _tick(
                    ledger, BEFORE, t, 78.0, symbol="TQQQ", status="no_fresh_quote" if t < "08:30" else "ok"
                )
    w = decisions.paper_decisions(cfg, ledger, BEFORE)["watch"]
    assert (w["minutes"], w["checked"], w["full"]) == (705, 705, 690)
    assert w["quotes"]["SOXL"] == [] and w["quotes"]["TQQQ"] == [
        {"from": "08:15", "to": "08:30", "kind": "no_quote", "minutes": 15}
    ]


def test_the_command_prints_either_ledgers_day(ledger, live, cfg, tmp_path, capsys):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    paper_db = ledger.execute("PRAGMA database_list").fetchone()[2]
    live_path = live.execute("PRAGMA database_list").fetchone()[2]
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL", ref=40.0)
    base = ["--config", str(path), "--db", paper_db, "decisions", "--date", BEFORE]
    assert cli.main(base) == 0
    assert json.loads(capsys.readouterr().out)["date"] == BEFORE
    assert cli.main([*base, "--live", "--live-db", live_path]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["mode"], out["since"], out["skips"]) == ("live", None, [])


def test_a_stretch_the_loop_did_not_run_is_its_gap_and_no_funds(ledger, cfg):
    _checks(ledger, BEFORE, [("08:15", "10:00"), ("10:30", "19:59")], phase="session")
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL")
    _tick(ledger, BEFORE, "10:30", 37.0, symbol="SOXL")
    w = decisions.paper_decisions(cfg, ledger, BEFORE)["watch"]
    assert [(g["from"], g["to"], g["kind"]) for g in w["gaps"]] == [("10:01", "10:30", "no_check")]
    assert w["quotes"]["SOXL"] == []


def test_a_fund_the_config_dropped_stays_on_the_sessions_it_traded(ledger, cfg):
    _reached(ledger)
    _lot(ledger, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 5, 37.2, BEFORE)
    _refusal(ledger, BEFORE, "once", "name_cap_full", symbol="SOXL", first="11:00", last="11:00", n=1)
    cfg["names"] = {"TQQQ": {}}
    got = decisions.paper_decisions(cfg, ledger, BEFORE)
    assert [f["symbol"] for f in got["funds"]] == ["TQQQ", "SOXL"]
    assert _arm(got, "session")["steps"]["SOXL"]["state"] == "bought"
    assert _arm(got, "once")["steps"]["SOXL"]["state"] == "skipped"


def test_a_fund_live_dropped_keeps_its_steps_on_the_session_it_bought_in(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _reached(ledger)
    _lot(live, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 5, 37.2, BEFORE)
    cfg["live"] = {**LIVE, "symbols": ["TQQQ"]}
    soxl = [f for f in decisions.live_decisions(cfg, live, ledger, BEFORE)["funds"] if f["symbol"] == "SOXL"]
    assert [(f["low"], [(s["price"], s["state"]) for s in f["steps"]]) for f in soxl] == [
        (36.92, [(37.2, "bought")])
    ]


@pytest.mark.parametrize(
    "cid",
    [
        orders.buy_id("SOXL", BEFORE, 3, 7, 35.09),
        orders.buy_id("SOXL", BEFORE, 1, 7, 35.1) + ".r2",
        orders.sell_id(f"session:SOXL:{BEFORE}:1", 7, 38.5) + ".x9",
        "by-hand",
        "ldr.b.SOXL",
        None,
    ],
)
def test_an_orders_terms_are_read_as_the_trading_module_reads_them(cid):
    theirs = orders.parse_id(cid) or {}
    ours = decisions._terms(cid)
    assert ours == (
        {} if not theirs else {"n": theirs.get("n"), "shares": theirs["shares"], "price": theirs["price"]}
    )


# --------------------------------------------------------------------------- a repeat the journal folds
def _again(live, d, cid, verb, first, last, why, n=2):
    _note(live, d, "order", f"{verb} buy SOXL {cid}", first=first, last=last, n=n, why=why)


@pytest.mark.parametrize(("last", "end"), [("20:00", "day_end"), ("17:00", "other")])
def test_an_order_placed_again_ends_by_its_last_cancel_not_its_first(live, ledger, cfg, last, end):
    cid = _buy(live, BEFORE, 1, 37.2, placed="11:45", state="cancelled", final=1, cancelled=last)
    _again(live, BEFORE, cid, "place", "08:15", "11:45", "level 1 at 37.20")
    _again(live, BEFORE, cid, "cancel", "11:30", last, "blocked")
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)
    assert [o["end"] for o in got["orders"]] == [end]
    assert [(e["at"], e["kind"], e["code"]) for e in got["log"]] == [
        ("08:15", "place", "level"),
        ("11:30", "cancel", "blocked"),
        ("11:45", "place", "level"),
        (last, "cancel", "after_disarm_at" if end == "day_end" else None),
    ]


def test_an_order_placed_again_that_the_broker_ended_is_the_brokers(live, ledger, cfg):
    cid = _buy(live, BEFORE, 1, 37.2, placed="11:45", state="expired", final=1, cancelled="11:30")
    _again(live, BEFORE, cid, "cancel", "11:30", "11:30", "blocked", n=1)
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["orders"][0]["end"] == "broker"


def test_a_note_written_now_and_then_is_a_reason_only_around_its_ends(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "cash_unreadable", first="10:00", last="12:00", n=3, symbol="-")
    _reached(ledger)
    assert _skips(cfg, live, ledger)[0]["why"] == "not_recorded"
    ledger.execute("DELETE FROM ladder_snapshots")
    _reached(ledger, at="12:00")
    assert _skips(cfg, live, ledger)[0]["why"] == "cash_unreadable"


# --------------------------------------------------------------------------- live: the day's edges
def test_a_check_before_the_hours_start_is_not_an_unarmed_one(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    at = datetime.fromisoformat(f"{BEFORE}T08:14:40").replace(tzinfo=clock.ET).timestamp()
    live.execute("UPDATE ladder_loop_iterations SET ran_at = ran_at + 40")
    live.execute(
        "INSERT INTO ladder_loop_iterations (ran_at, session_date, phase, status) "
        "VALUES (?, ?, 'reconcile', 'ok')",
        (at, BEFORE),
    )
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert (w["full"], w["gaps"]) == (705, [])
    _began(live)
    _reached(ledger, at="08:15")
    assert _skips(cfg, live, ledger)[0]["why"] == "not_recorded"


def test_a_half_days_hours_end_with_its_extended_trading(live, ledger, cfg):
    half = "2026-11-27"
    _checks(live, half, [("08:15", "16:59")])
    _checks(ledger, half, [("08:15", "16:59")], phase="session")
    for got in (
        decisions.live_decisions(cfg, live, ledger, half),
        decisions.paper_decisions(cfg, ledger, half),
    ):
        w = got["watch"]
        assert (w["to"], w["until"], w["minutes"], w["full"], w["gaps"]) == ("17:00", "17:00", 525, 525, [])
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]["until"] == "20:00"


def test_a_fund_added_since_has_no_skip_on_a_day_live_did_not_trade_it(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    live_db.save_reference_latch(live, "SOXL", BEFORE, 40.0, STAMP.format(d=BEFORE, t="08:15"))
    _reached(ledger)
    _tick(ledger, BEFORE, "11:00", 70.0, symbol="TQQQ", ref=80.0)
    for funds in (["SOXL", "TQQQ"], ["TQQQ"]):  # one added, then the old one removed
        cfg["live"] = {**LIVE, "symbols": funds}
        got = decisions.live_decisions(cfg, live, ledger, BEFORE)
        assert [s["symbol"] for s in got["skips"]] == ["SOXL"]
        assert [(f["symbol"], f["steps"][0]["state"]) for f in got["funds"]] == [("SOXL", "skipped")]


def test_the_shown_session_says_whether_live_could_buy_in_it(live, ledger, cfg):
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")], phase="reconcile")
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["counted"] is False
    _checks(live, TODAY, [("08:15", "14:40")])
    assert decisions.live_decisions(cfg, live, ledger, TODAY)["counted"] is True


def test_a_step_has_its_last_orders_price_and_the_close_live_latched(live, ledger, cfg):
    _reached(ledger, bid=38.0)
    live_db.save_reference_latch(live, "SOXL", BEFORE, 40.1, STAMP.format(d=BEFORE, t="08:15"))
    # The newer price keeps the older row's id where that order was placed again.
    _buy(live, BEFORE, 1, 37.29, placed="09:30")
    _buy(live, BEFORE, 1, 37.2, placed="08:15", state="cancelled", final=1, cancelled="09:30")
    f = decisions.live_decisions(cfg, live, ledger, BEFORE)["funds"][0]
    assert (f["ref_close"], f["steps"][0]["price"]) == (40.1, 37.29)


def test_a_step_with_an_ended_order_says_the_cap_keeps_a_buy_from_resting(live, ledger, cfg):
    cfg["live"] = {**LIVE, "max_open_lots": 1, "max_open_lots_total": 1, "max_open_lots_per_group": 1}
    _reached(ledger)
    _lot(live, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 5, 37.2, BEFORE)
    _buy(live, BEFORE, 2, 34.6, state="cancelled", final=1, cancelled="10:12")
    steps = decisions.live_decisions(cfg, live, ledger, BEFORE)["funds"][0]["steps"]
    assert [(s["step"], s["state"], s["why"]) for s in steps[:2]] == [
        (1, "bought", None),
        (2, "waiting", "name_cap_full"),
    ]


def test_an_alert_about_a_lot_names_its_fund(live, ledger, cfg):
    _began(live)
    _note(live, BEFORE, "alert", "partial_buy", first="11:00", symbol=f"session:SOXL:{BEFORE}:1")
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)
    assert got["alerts"][0]["symbol"] == "SOXL" and got["log"][-1]["symbol"] == "SOXL"


def test_a_stretch_with_no_fresh_quote_is_missed(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "no_fresh_quote", first="10:00", last="10:29", n=30)
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert ([g["kind"] for g in w["gaps"]], w["full"]) == (["no_quote"], 675)


# --------------------------------------------------------------------------- paper: what is a skip
def _refused(ledger, last):
    _tick(ledger, BEFORE, "10:00", 37.0, symbol="SOXL", ref=40.0)
    kw = {"symbol": "SOXL", "detail": {"level": 37.2}}
    _refusal(ledger, BEFORE, "session", "arm_cap_full", first="09:30", last=last, n=20, **kw)
    _lot(ledger, f"session:SOXL:{BEFORE}:1", "session", "SOXL", 20, 37.2, BEFORE)  # at 10:00


def test_a_step_refused_and_then_bought_is_not_skipped(ledger, cfg):
    _refused(ledger, "09:59")
    got = decisions.paper_decisions(cfg, ledger, BEFORE)
    assert got["skipped"] == 0 and _arm(got, "session")["steps"]["SOXL"]["state"] == "bought"


def test_a_refusal_after_that_buy_is_a_later_step_with_no_price_on_record(ledger, cfg):
    _refused(ledger, "14:00")
    s = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "session")["steps"]["SOXL"]
    assert (s["state"], s["price"], s["at"], s["bought"]) == ("skipped", None, "14:00", 1)


def test_an_arm_switched_off_stops_counting_and_is_not_in_the_days_total(ledger, cfg):
    for d in ("2026-11-20", "2026-11-23", BEFORE):
        _tick(ledger, d, "10:00", 37.0, symbol="SOXL", ref=40.0)
    _refusal(ledger, "2026-11-20", "once", "name_cap_full", symbol="SOXL", detail={"level": 37.2})
    _refusal(ledger, "2026-11-23", "once", "name_cap_full", symbol="SOXL", detail={"level": 37.2})
    assert _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "once")["sessions"] == 3  # with no lot yet
    cfg["arms"] = {**cfg["arms"], "once": {**cfg["arms"]["once"], "enabled": False}}
    assert decisions.paper_decisions(cfg, ledger, "2026-11-23")["skipped"] == 0
    _lot(ledger, "x", "once", "SOXL", 20, 37.2, "2026-11-23")
    got = _arm(decisions.paper_decisions(cfg, ledger, "2026-11-23"), "once")
    assert got["sessions"] == 2 and got["steps"]["TQQQ"]["why"] == "arm_off"


def test_a_fund_the_loop_did_not_read_has_no_quotes_to_miss(ledger, cfg):
    _checks(ledger, BEFORE, [("08:15", "19:59")], phase="session")
    _tick(ledger, BEFORE, "08:15", 37.0, symbol="SOXL")
    assert list(decisions.paper_decisions(cfg, ledger, BEFORE)["watch"]["quotes"]) == ["SOXL"]


def test_one_lot_a_session_has_one_step_to_skip(live, ledger, cfg):
    cfg["live"] = {**LIVE, "arm": "once"}
    _began(live)
    _checks(live, BEFORE, [("08:15", "19:59")])
    _reached(ledger, bid=30.0)
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)
    assert got["skips_known"] is True and [(s["step"], s["price"]) for s in got["skips"]] == [(1, 37.2)]
    _lot(live, f"once:SOXL:{BEFORE}:1", "once", "SOXL", 5, 37.2, BEFORE)
    assert _skips(cfg, live, ledger) == []


def test_a_cancel_taken_after_one_refused_is_the_ending(live, ledger, cfg):
    cid = _buy(live, BEFORE, 1, 37.2, state="expired", final=1, cancelled="16:00")
    _note(live, BEFORE, "refused", f"cancel buy SOXL {cid} failed", first="15:59", why="blocked")
    _note(live, BEFORE, "order", f"cancel buy SOXL {cid}", first="16:00", why="blocked")
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["orders"][0]["end"] == "stopped"


def test_an_arm_has_no_step_before_its_record(ledger, cfg):
    _reached(ledger)
    _lot(ledger, "x", "session", "SOXL", 20, 37.2, TODAY)
    s = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "session")["steps"]["SOXL"]
    assert (s["state"], s["price"], s["why"]) == ("not_traded", None, "not_begun")
    ledger.execute("DELETE FROM ladder_positions")  # and one with no record at all has none but today's
    s = _arm(decisions.paper_decisions(cfg, ledger, BEFORE), "session")["steps"]["SOXL"]
    assert s["why"] == "not_begun"


def test_trouble_noted_for_each_fund_is_said_once_and_a_quotes_names_its_fund(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    for f, n in (("SOXL", 20), ("TQQQ", 19)):
        _note(live, BEFORE, "blocked", "cash_unreadable", first="10:00", last="15:00", n=n, symbol=f)
        _note(live, BEFORE, "blocked", "no_fresh_quote", first="10:00", last="15:00", n=n, symbol=f)
    w = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]
    assert [(s["kind"], s["symbol"], s["checks"]) for s in w["scattered"]] == [
        ("cash_unreadable", None, 20),
        ("no_quote", "SOXL", 20),
        ("no_quote", "TQQQ", 19),
    ]


def test_trouble_in_the_minute_still_running_draws_none_before_it(live, ledger, cfg):
    _checks(live, TODAY, [("08:15", "14:40")])
    _note(live, TODAY, "blocked", "cash_unreadable", first="10:00", last="14:40", n=9)
    w = decisions.live_decisions(cfg, live, ledger, TODAY)["watch"]
    assert [(g["from"], g["to"]) for g in w["gaps"]] == [("10:00", "10:01")]


def test_trouble_inside_minutes_already_missed_is_not_said_again(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "positions_unreadable", first="17:20", last="18:46", n=80, symbol="-")
    _note(live, BEFORE, "blocked", "cash_unreadable", first="17:21", last="18:39", n=7)
    assert decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]["scattered"] == []
    _note(live, BEFORE, "blocked", "no_fresh_quote", first="17:21", last="19:10", n=7)
    assert len(decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]["scattered"]) == 1


def test_one_funds_trouble_under_two_arms_is_counted_together(live, ledger, cfg):
    _checks(live, BEFORE, [("08:15", "19:59")])
    _note(live, BEFORE, "blocked", "cash_unreadable", first="10:00", last="11:00", n=10)
    _note(live, BEFORE, "blocked", "cash_unreadable", first="14:00", last="15:00", n=10)
    live.execute("UPDATE ladder_decisions SET arm = 'once' WHERE first_ts LIKE '%T14:%'")
    got = decisions.live_decisions(cfg, live, ledger, BEFORE)["watch"]["scattered"]
    assert [(s["from"], s["to"], s["checks"]) for s in got] == [("10:00", "15:01", 20)]

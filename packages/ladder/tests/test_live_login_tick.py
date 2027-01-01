"""The tick of a second real account (`live_accounts.<login>`): its own arm record, no fund another real
account has, the cap over every account together, its own cash and no short sale. Fake brokers only."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from test_live_logins import (  # noqa: F401 -- `main_again`, `suite` and `keyring` are fixtures
    LOGIN,
    THEIRS,
    keyring,
    login_config,
    main_again,
    suite,
    view,
    write_config,
)
from test_live_tick import ACCOUNT, DAY, FakeBroker, at

from cherrypick.ladder import live_account, live_db, live_loop, live_tick, orders, other_accounts

KEY = "ladder.margin"
BUY1 = "ldr.b.SOXL.20261123.1.8x3720"
BUY2 = "ldr.b.SOXL.20261123.2.8x3459"
YESTERDAY = "2026-11-20"


@pytest.fixture
def margin(cache, monkeypatch, tmp_path):
    """The margin login's process, armed for the day, with SOXL quoted above both of its buy levels."""
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: True)
    cache.summary("SOXL", DAY, prev_day_close=40.0)
    cache.quote("SOXL", 38.0, 38.02)
    live_account.activate(LOGIN)
    arm()

    class World:
        pass

    w = World()
    w.cache, w.conn, w.broker = cache, live_db.connect(), FakeBroker()
    return w


def arm(key=KEY, day=DAY, **stamp):
    stamp = {"symbols": ["SOXL", "TQQQ"], **stamp}
    _live.write_arm_record(key, date=day, at="t", armed_by="test", stamp=stamp)


def config(drop=(), **over) -> dict:
    return login_config(drop=drop, **{"dry_run": False, **over})


def tick(w, cfg=None, hhmm="09:00", day=DAY):
    return live_tick.run_once(
        view(cfg or config()),
        broker=w.broker,
        conn=w.conn,
        cache_path=w.cache.path,
        when=at(hhmm, day),
        designated=THEIRS,
    )


def main_ledger():
    path = _home.home() / "data" / "ladder" / "live_trades.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return live_db.connect(str(path))


def main_lot(symbol="TQQQ", shares=3, price=90.0, n=1):
    conn = main_ledger()
    row = {
        "position_id": f"session:{symbol}:{YESTERDAY}:{n}", "arm": "session", "symbol": symbol,
        "entry_rule": "session", "target_rule": "fixed", "quantity": shares, "buy_price": price,
        "buy_level": price,
        "buy_session": YESTERDAY, "buy_time": f"{YESTERDAY}T10:00:00-05:00", "status": "open",
        "entry_value": -shares * price,
    }  # fmt: skip
    live_db.save_position(conn, row)
    conn.commit()
    conn.close()


def main_buy(symbol="TQQQ", shares=3, price=90.0, n=1):
    conn = main_ledger()
    row = {
        "client_id": orders.buy_id(symbol, DAY, n, shares, price), "order_id": str(n), "side": "buy",
        "symbol": symbol, "shares": shares, "limit_price": price, "state": "working", "final": 0,
    }  # fmt: skip
    live_db.save_order(conn, row)
    conn.commit()
    conn.close()


def total(cfg, **over) -> dict:
    return {**cfg, "live_total": {**cfg["live_total"], **over}}


def reasons(w, mode="blocked") -> list[str]:
    rows = w.conn.execute("SELECT reason FROM ladder_decisions WHERE mode = ?", (mode,))
    return [r[0] for r in rows]


def held_lot(w) -> str:
    """Buy level 1 fills, and the lot's sell rests beside buy level 2."""
    tick(w)
    w.broker.fill(w.broker.order_id_of(BUY1), 37.2)
    tick(w, hhmm="09:01")
    [sell] = w.broker.placed("sell")
    return sell


# --------------------------------------------------------------------------- it trades its own block
def test_it_buys_its_own_funds_and_sells_each_lot(margin):
    out = tick(margin)
    assert out["placed"] == 2 and margin.broker.placed() == [BUY1, BUY2]
    margin.broker.fill(margin.broker.order_id_of(BUY1), 37.2)
    tick(margin, hhmm="09:01")
    assert margin.broker.placed("sell") == [orders.sell_id(f"session:SOXL:{DAY}:1", 8, 38.69)]
    known = _home.state_dir() / "live_known_orders"
    assert [p.name for p in known.glob("*.json")] == [f"{KEY}.json"]


def test_dry_run_sends_nothing_and_keeps_the_figures_for_status(margin):
    main_lot(shares=3, price=90.0)
    tick(margin, config(dry_run=True))
    assert margin.broker.book == {}
    checks = live_loop.status(view(), designated=THEIRS, when=at("09:01"))["checks"]
    assert checks["cash"]["cash_balance"] == 50_000.0 and checks["cash"]["kind"] == "margin"
    assert checks["other_accounts"] == {"funds": {"TQQQ": "main"}, "open_dollars": 270.0, "unreadable": []}


# --------------------------------------------------------------------------- the arm (13, 14)
def records() -> dict[str, dict]:
    return {p.name.split("-live-arm")[0]: json.loads(p.read_text(encoding="utf-8"))
            for p in _home.state_dir().glob("*-live-arm.json")}  # fmt: skip


@pytest.mark.parametrize("ending", ["disarm_at", "stale", "went_live", "marked", "gate_off", "persists_off"])
def test_its_arm_ends_without_touching_main_s(margin, ending):
    arm("ladder", persists=True, dry_run=False)
    before, events = _live.arm_record_path("ladder").read_bytes(), _live.arm_events("ladder")
    cfg, hhmm, standing = config(), "09:01", {"persists": True, "dry_run": False}
    tick(margin)
    if ending == "disarm_at":
        hhmm = "20:00"
    elif ending == "stale":
        arm(day=YESTERDAY)
    elif ending == "went_live":
        arm(persists=True, dry_run=True)
        cfg = config(arm_persists=True)
    elif ending == "marked":
        _live.mark_disarming(KEY, at=at("09:00").isoformat(), actor="test")
    elif ending == "gate_off":
        arm(**standing)
        cfg = config(arm_persists=True, enabled=False)
    else:
        arm(day=YESTERDAY, **standing)
    tick(margin, cfg, hhmm)
    assert set(records()) == {"ladder"}
    assert _live.arm_record_path("ladder").read_bytes() == before
    if ending in ("disarm_at", "marked", "gate_off", "persists_off"):
        assert margin.broker.cancelled() == [BUY1, BUY2]
    assert _live.arm_events("ladder") == events


def test_main_s_tick_never_touches_its_arm(margin):
    arm("ladder", day=YESTERDAY)
    before = _live.arm_record_path(KEY).read_bytes()
    live_account.activate(None)
    cfg = config()
    live_tick.run_once(cfg, broker=FakeBroker(), conn=main_ledger(), cache_path=margin.cache.path,
                       when=at("09:00"), designated=ACCOUNT)  # fmt: skip
    assert set(records()) == {KEY} and _live.arm_record_path(KEY).read_bytes() == before


def test_main_s_arm_is_not_its_own(margin):
    _live.disarm(KEY)
    arm("ladder", persists=True, dry_run=False)
    out = tick(margin, config(arm_persists=True))
    assert out["armed_today"] is False and margin.broker.placed() == []


def test_the_halt_flag_cancels_its_buys_and_leaves_its_sells(margin):
    sell = held_lot(margin)
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    tick(margin, hhmm="09:02")
    assert margin.broker.cancelled() == [BUY2]
    assert margin.broker.book[margin.broker.order_id_of(sell)]["status"] == "Live"


# --------------------------------------------------------------------------- arming from the command line
def run(tmp_path, capsys, cfg, *command) -> tuple[int, dict]:
    code = live_loop.main(["--config", write_config(tmp_path, cfg), "--login", LOGIN, *command])
    text = capsys.readouterr().out
    return code, json.loads(text[text.rindex("\n{") + 1 if "\n{" in text else 0 :])


@pytest.mark.parametrize("word", [None, "yes", "Y"])
def test_arming_it_needs_exactly_yes(margin, tmp_path, capsys, word):
    _live.disarm(KEY)
    code, out = run(tmp_path, capsys, config(), "--arm", *(["--confirm", word] if word else []))
    assert code == 1 and "YES" in out["error"] and records() == {}


@pytest.mark.parametrize("command", [["--arm", "--confirm", "YES"], ["--install-task"]])
def test_arming_it_writes_its_record_from_its_own_block(margin, tmp_path, capsys, command):
    """Main's block says live and per-day; the login's says dry-run and standing."""
    _live.disarm(KEY)
    cfg = config(dry_run=True, arm_persists=True)
    code, out = run(tmp_path, capsys, cfg, *command)
    assert code == 0 and out["dry_run"] is True and out["standing"] is True
    [(key, record)] = records().items()
    assert key == KEY and record["persists"] is True and record["dry_run"] is True


def test_main_s_switches_do_not_arm_it(margin, tmp_path, capsys):
    _live.disarm(KEY)
    code, out = run(tmp_path, capsys, config(enabled=False, drop=("gate0_confirmed",)), "--install-task")
    assert code == 1 and out["unmet_gates"] == ["live.enabled", "live.gate0_confirmed"] and records() == {}


@pytest.mark.parametrize("entry", ["good", "gone", "unreadable"])
def test_disarming_it_works_whatever_its_config_says(margin, tmp_path, capsys, entry):
    arm("ladder")
    arm(**{"persists": True, "dry_run": False})
    tick(margin, config(arm_persists=True))
    cfg = config(arm_persists=True)
    path = write_config(tmp_path, cfg if entry == "good" else {**cfg, "live_accounts": {}})
    if entry == "unreadable":
        (tmp_path / "ladder.json").write_text("{", encoding="utf-8")
    assert live_loop.main(["--config", path, "--login", LOGIN, "--disarm"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["disarming"] is True and out["resting_buys"] == 2
    assert _live.disarming(records()[KEY]) is not None and _live.disarming(records()["ladder"]) is None


# --------------------------------------------------------------------------- one fund, one real account (15)
def test_a_fund_main_lists_takes_no_buy(margin):
    cfg = config()
    cfg["live"]["symbols"] = ["TQQQ", "soxl"]
    tick(margin, cfg)
    assert margin.broker.placed() == [] and "fund_in_other_account" in reasons(margin)


def test_its_own_fund_is_not_taken_for_another_account_s(margin):
    assert other_accounts.read(view(config()))["funds"] == {"TQQQ": "main"}


@pytest.mark.parametrize("theirs", [main_lot, main_buy], ids=["held", "resting"])
def test_a_fund_in_main_s_ledger_takes_no_buy(margin, theirs):
    theirs("SOXL", 8, 37.0)
    tick(margin)
    assert margin.broker.placed() == [] and "fund_in_other_account" in reasons(margin)


def test_a_fund_main_takes_up_loses_its_buy_and_keeps_its_sell(margin):
    sell = held_lot(margin)
    cfg = config()
    cfg["live"]["symbols"] = ["TQQQ", "SOXL"]
    tick(margin, cfg, "09:02")
    assert margin.broker.cancelled() == [BUY2]
    # The sell ends at the broker unfilled: it is placed again, main's interest or not.
    margin.broker.book[margin.broker.order_id_of(sell)].update(status="Expired", terminal=True)
    tick(margin, cfg, "09:03")
    assert margin.broker.placed("sell") == [sell, f"{sell}.r1"]
    assert margin.broker.placed("buy") == [BUY1, BUY2]


@pytest.mark.parametrize("why", ["fund", "total"])
def test_a_buy_that_must_go_goes_while_a_mark_is_missing(margin, why):
    """With no mark on a held fund the planner keeps what rests; these two reasons still cancel it."""
    held_lot(margin)
    margin.cache.quote("SOXL", 38.0, 38.02, age=5000)
    cfg = config()
    tick(margin, cfg, "09:02")
    assert "breaker_no_mark" in reasons(margin) and margin.broker.cancelled() == []
    if why == "fund":
        cfg["live"]["symbols"] = ["SOXL"]
    else:
        cfg = total(cfg, max_open_dollars=400)
    tick(margin, cfg, "09:03")
    assert margin.broker.cancelled() == [BUY2]


# --------------------------------------------------------------------------- the total (16, 17, 18)
def test_the_accounts_together_stay_under_the_dollar_total(margin):
    main_lot(shares=3, price=90.0)  # 270
    main_buy(shares=3, price=80.0)  # 240 resting
    tick(margin, total(config(), max_open_dollars=270 + 240 + 297.6))
    assert margin.broker.placed() == [BUY1] and "live_total_dollars" in reasons(margin)


def test_the_accounts_together_stay_under_the_group_total(margin):
    main_lot(n=1)
    main_buy(n=1)
    groups = {"semis": ["TQQQ", "SOXL"]}
    tick(margin, total(config(), max_open_lots_per_group=3, correlated_groups=groups))
    assert margin.broker.placed() == [BUY1] and "live_total_group" in reasons(margin)


def test_main_s_lots_do_not_fill_its_own_caps(margin):
    """The other account counts against `live_total` only: this one's own caps are its own."""
    for n in (1, 2, 3):
        main_lot(n=n)
    tick(margin)
    assert margin.broker.placed() == [BUY1, BUY2]


def test_a_buy_main_places_between_two_ticks_cancels_one_that_no_longer_fits(margin):
    cfg = total(config(), max_open_dollars=600)
    tick(margin, cfg)
    assert margin.broker.placed() == [BUY1, BUY2]
    main_buy(shares=3, price=90.0)
    tick(margin, cfg, "09:01")
    assert margin.broker.cancelled() == [BUY2]


def resting_buy(symbol, n, price) -> dict:
    eid = orders.buy_id(symbol, DAY, n, 3, price)
    return {"external_identifier": eid, "order_id": eid, "status": "Live"}


@pytest.mark.parametrize("room", [540, 539])
def test_a_buy_kept_without_a_reference_counts_against_the_total(room):
    """SOXL has no reference close, so its buy stays. TQQQ's is still wanted and goes when both do not fit."""
    live = {**view(config())["live"], "symbols": ["TQQQ", "SOXL"], "max_open_lots": 1}
    live = {**live, "lot_dollars": 280, "max_open_dollars": 1000, "max_open_lots_total": 2}
    working = [resting_buy("SOXL", 1, 87.0), resting_buy("TQQQ", 1, 93.0)]
    limits = {"max_open_dollars": room, "max_open_lots_per_group": 6, "correlated_groups": {}}
    plan = orders.plan(
        live, orders.arm_rule(view(config())), when=at("09:00", DAY), armed=True,
        ref_close={"TQQQ": 100.0}, lots=[], working=working, marks={"TQQQ": 95.0, "SOXL": 90.0},
        together={"limits": limits, "rows": []},
    )  # fmt: skip
    gone = [a.external_identifier for a in plan.actions if a.kind == "cancel"]
    assert gone == ([] if room == 540 else [working[1]["external_identifier"]])


def test_a_ledger_being_written_is_read_as_it_was(margin):
    """Main's tick may hold its ledger open for writing in the same minute."""
    main_lot("TQQQ")
    conn = main_ledger()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE ladder_positions SET quantity = 99")
    other = other_accounts.read(view(config()))
    assert other["unreadable"] == [] and [r["shares"] for r in other["rows"]] == [3]
    conn.rollback()


def test_a_ledger_that_reads_again_gets_its_buys_back(margin):
    """The ladder's own cancel does not lose the level for the day."""
    tick(margin)
    path = _home.home() / "data" / "ladder" / "live_trades.db"
    path.write_text("not a database", encoding="utf-8")
    tick(margin, hhmm="09:01")
    assert margin.broker.cancelled() == [BUY1, BUY2]
    path.write_bytes(b"")
    main_ledger().close()
    tick(margin, hhmm="09:02")
    tick(margin, hhmm="09:03")
    assert margin.broker.placed() == [BUY1, BUY2, BUY1, BUY2]


@pytest.mark.parametrize("ledger", ["main", "ira2"])
def test_an_unreadable_ledger_stops_the_buys_and_leaves_the_sells(margin, ledger):
    sell = held_lot(margin)
    folder = _home.home() / "data" / "ladder"
    path = folder / "live_trades.db" if ledger == "main" else folder / "ira2" / "live_trades.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not a database", encoding="utf-8")  # ira2 has no entry: it is found by its folder
    tick(margin, hhmm="09:02")
    assert margin.broker.cancelled() == [BUY2] and margin.broker.placed("sell") == [sell]
    assert "other_ledger_unreadable" in reasons(margin)
    assert any(r.startswith(f"other_ledger_unreadable: {ledger}") for r in reasons(margin, "alert"))


def test_a_ledger_that_was_never_written_is_empty(margin):
    assert not (_home.home() / "data" / "ladder" / "live_trades.db").exists()
    assert other_accounts.read(view(config())) == {"funds": {"TQQQ": "main"}, "rows": [], "unreadable": []}


def test_a_paper_pair_s_ledger_is_not_counted(margin):
    folder = _home.home() / "data" / "ladder" / "alpaca.paper"
    folder.mkdir(parents=True)
    (folder / "live_trades.db").write_text("not a database", encoding="utf-8")
    assert other_accounts.read(view(config()))["unreadable"] == []


@pytest.mark.parametrize("bad", [None, {"max_open_dollars": 0}])
def test_without_a_valid_total_it_buys_nothing(margin, bad):
    sell = held_lot(margin)
    cfg = config()
    cfg.pop("live_total")
    if bad is not None:
        cfg["live_total"] = bad
    tick(margin, cfg, "09:02")
    assert margin.broker.cancelled() == [BUY2] and margin.broker.placed("sell") == [sell]
    assert "live_total_invalid" in reasons(margin)
    assert any(r.startswith("live_total_invalid: live_total") for r in reasons(margin, "alert"))


# --------------------------------------------------------------------------- its own cash (19)
def funds(**over) -> dict:
    return {"margin_or_cash": "Margin", "cash_balance": 5000.0, "cash_available_to_withdraw": 5000.0,
            "equity_buying_power": 5000.0, "pending_cash": 0.0, **over}  # fmt: skip


@pytest.mark.parametrize("short", ["cash_balance", "cash_available_to_withdraw", "equity_buying_power"])
def test_a_buy_its_own_cash_cannot_pay_for_waits(margin, short):
    margin.broker.funds = funds(**{short: 400.0})
    tick(margin)
    assert margin.broker.placed() == [BUY1]  # 297.60; the second needs 276.72 of the 102.40 left
    assert [r for r in reasons(margin) if r.startswith("own_cash_short")]
    tick(margin, hhmm="09:01")  # the resting buy counts first, and stays
    assert margin.broker.placed() == [BUY1] and margin.broker.cancelled() == []


def test_a_missing_cash_figure_buys_nothing(margin):
    margin.broker.funds = funds(cash_balance=None)
    tick(margin)
    assert margin.broker.placed() == [] and "cash_unreadable" in reasons(margin)


def test_borrowing_is_not_built(margin):
    tick(margin, config(borrow=True))
    assert margin.broker.placed() == [] and "borrow_not_built" in reasons(margin)
    tick(margin, config(borrow=False), "09:01")
    assert margin.broker.placed() == [BUY1, BUY2]


# --------------------------------------------------------------------------- no short sale (20)
def ending_sell(w) -> str:
    """A held lot whose resting sell the broker has just ended, so the next plan wants a new one."""
    sell = held_lot(w)
    w.broker.book[w.broker.order_id_of(sell)].update(status="Expired", terminal=True)
    return sell


@pytest.mark.parametrize("read", ["short", "unreadable"])
def test_a_margin_account_sells_nothing_it_may_not_hold(margin, read):
    sell = ending_sell(margin)
    margin.broker.shares["SOXL"] = 3 if read == "short" else 8
    margin.broker.positions_error = read == "unreadable"
    tick(margin, hhmm="09:02")
    assert margin.broker.placed("sell") == [sell]
    assert any(r.startswith("sell_held_back") for r in reasons(margin, "alert"))


def test_a_resting_sell_stays_when_shares_are_missing(margin):
    sell = held_lot(margin)
    margin.broker.shares["SOXL"] = 3
    tick(margin, hhmm="09:02")
    assert sell not in margin.broker.cancelled()


@pytest.mark.parametrize(("kind", "held"), [("Cash", False), (None, True)])
def test_only_an_account_known_to_be_cash_may_sell_on_a_shortfall(margin, kind, held):
    sell = ending_sell(margin)
    margin.broker.shares["SOXL"] = 3
    margin.broker.funds = funds(margin_or_cash=kind)
    tick(margin, hhmm="09:02")
    assert margin.broker.placed("sell") == ([sell] if held else [sell, f"{sell}.r1"])


# --------------------------------------------------------------------------- main reads nothing new
def test_main_reads_no_other_ledger_and_no_total(margin, monkeypatch):
    margin.conn.close()
    monkeypatch.setattr(other_accounts, "read", lambda _config: pytest.fail("main read another ledger"))
    live_account.activate(None)
    arm("ladder")
    margin.cache.summary("TQQQ", DAY, prev_day_close=100.0)
    margin.cache.quote("TQQQ", 95.0, 95.1)
    cfg, broker = config(), FakeBroker()
    cfg["live_total"] = "garbage"
    broker.positions_error = False
    live_tick.run_once(cfg, broker=broker, conn=main_ledger(), cache_path=margin.cache.path,
                       when=at("09:00"), designated=ACCOUNT)  # fmt: skip
    assert broker.placed()[0] == "ldr.b.TQQQ.20261123.1.10x9300"

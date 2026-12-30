"""One live tick against a fake broker: reconcile, manage, select, enter. Nothing is ever sent."""

import ast
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import home, killcriteria, live
from cherrypick.core.clock import ET
from test_live_gates import ACCOUNT, config
from test_live_select import review, row

from cherrypick.earnings import credentials, dividends, live_db, live_loop, live_tick

DAY, NEXT = "2027-01-14", "2027-01-15"
SHORT, LONG = (1.95, 2.05), (0.45, 0.55)  # each leg's bid and ask: the condor's mid is 3.00


class FakeBroker:
    """What the tick may ask of the broker. A real submission, a replace or a cancel fails the test."""

    def __init__(self):
        self.placed: list[dict] = []
        self.calls: list[str] = []
        self.working: list[dict] | None = []
        self.held: list[dict] | None = []
        self.states: dict[str, dict] = {}
        self.quotes = {"Sell": SHORT, "Buy": LONG}
        self.bad: dict[str, tuple | None] = {}  # one leg's own quote, None for no quote
        self.refusal: str | None = None

    def working_orders(self):
        self.calls.append("working_orders")
        if self.working is None:
            raise RuntimeError(f"no answer for account {ACCOUNT}")
        return self.working

    def positions(self):
        self.calls.append("positions")
        return self.held

    def status(self, order_id):
        return self.states.get(order_id, {"status": None})

    def rest_quotes(self, *, options=(), indices=()):
        self.calls.append("rest_quotes")
        out = {}
        for occ in options:
            strike = int(occ[-8:]) / 1000
            pair = self.bad.get(occ, self.quotes["Sell" if strike in (90, 110) else "Buy"])
            if pair:
                out[occ] = {"bid": pair[0], "ask": pair[1], "mid": sum(pair) / 2}
        return {"options": out, "indices": {}}

    def place(self, spec, live):
        assert live is False, "a live submission"
        self.placed.append(spec)
        if self.refusal:
            return {"ok": False, "error": self.refusal}
        return {"ok": True, "dry_run": True, "account_number": ACCOUNT, "buying_power": {"change": -700}}

    def replace(self, *_a, **_k):
        raise AssertionError("a replace")

    def cancel(self, *_a, **_k):
        raise AssertionError("a cancel")


@pytest.fixture(autouse=True)
def suite(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(credentials, "live_account", lambda: ACCOUNT)
    monkeypatch.setattr(dividends, "lookup_for", lambda _config: None)
    home.home().mkdir(parents=True)
    home.config_path().write_text(json.dumps({"modules": {"earnings": {"enabled": True}}}), encoding="utf-8")


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def paper(tmp_path):
    """A paper ledger whose scan ran today. Returns a writer of condors and their reviews."""
    path = str(tmp_path / "paper.db")
    conn = live_db.connect(path)

    def scan(*rows, day=DAY):
        with conn:
            conn.execute("INSERT INTO scan_log (scan_date, symbol) VALUES (?, 'ZZZ')", (day,))
            for r in rows:
                doc = {**r, "expiration": NEXT}
                conn.execute(
                    f"INSERT INTO trades ({', '.join(doc)}) VALUES ({', '.join('?' for _ in doc)})",
                    list(doc.values()),
                )
                rev = review(r["symbol"])
                conn.execute(
                    f"INSERT INTO entry_reviews ({', '.join(rev)}) VALUES ({', '.join('?' for _ in rev)})",
                    list(rev.values()),
                )

    scan.path = path
    yield scan
    conn.close()


def arm(day=DAY):
    live.write_arm_record("earnings", date=day, at=f"{day}T09:00:00-05:00", armed_by="test")


def at(hhmm, day=DAY):
    return datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=ET)


def tick(broker, hhmm="15:45", day=DAY, cfg=None, paper=None):
    return live_tick.run_once(
        cfg or config(),
        broker=broker,
        when=at(hhmm, day),
        cache_path=str(home.home() / "no_cache.db"),
        paper_path=paper.path if paper else str(home.home() / "no_paper.db"),
    )


def journal(action=None, day=DAY):
    conn = live_db.connect()
    try:
        return live_db.decisions(conn, day, action=action)
    finally:
        conn.close()


def reasons(action, day=DAY):
    return [(d["symbol"], d["reason"]) for d in journal(action, day)]


def hold(broker, symbol="AAA", **kw):
    """An open live condor, held at the broker too."""
    source = row(symbol)
    trade = {
        "order_id": f"live-{symbol}",
        "symbol": symbol,
        "strategy": "iron_condor",
        "expiration": NEXT,
        "legs_json": source["legs_json"],
        "entry_credit": 3.0,
        "opened_at": at("15:46").timestamp(),
        **kw,
    }
    conn = live_db.connect()
    live_db.save_trade(conn, trade)
    conn.close()
    for leg in json.loads(source["legs_json"]):
        quantity = -1 if leg["action"] == "Sell to Open" else 1
        broker.held.append({"symbol": leg["symbol"], "quantity": quantity})


def ledger(sql, *args):
    conn = live_db.connect()
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def events():
    return [
        (e["action"], e["reason"], e["gate"]) for e in ledger("SELECT * FROM management_events ORDER BY id")
    ]


# --------------------------------------------------------------------------- entry
def test_an_armed_tick_selects_once_and_asks_for_a_dry_run(broker, paper):
    paper(row("AAA"))
    arm()
    out = tick(broker, paper=paper)
    assert out["entries"] == "ok" and out["intents"] == 1
    [spec] = broker.placed
    assert (spec["price"], spec["price_effect"]) == (3.0, "credit")
    [entry] = journal("entry")
    assert entry["detail"]["floor"] == 2.7 and entry["detail"]["buying_power"] == {"change": -700}
    tick(broker, "15:46", paper=paper)
    assert len(broker.placed) == 1
    assert ledger("SELECT * FROM trades") == [] and ledger("SELECT * FROM live_orders") == []


def test_a_hand_set_dry_run_false_still_sends_nothing(broker, paper):
    paper(row("AAA"))
    arm()
    assert tick(broker, paper=paper, cfg=config(dry_run=False))["dry_run"] is True
    assert len(broker.placed) == 1  # `FakeBroker.place` fails on a live submission


def test_the_adapter_refuses_a_live_submission():
    adapter = live_tick.BrokerAdapter()
    for result in (adapter.place({}, True), adapter.replace("1", {}, True)):
        assert result["ok"] is False and result["unmet_gates"] == [live_tick.SENDS_NOTHING]


def test_without_validation_the_broker_is_not_asked(broker, paper):
    paper(row("AAA"))
    arm()
    tick(broker, paper=paper, cfg=config(validate_dry_run=False))
    assert broker.placed == [] and len(journal("entry")) == 1


def test_no_paper_scan_today_enters_nothing(broker, paper):
    paper(row("AAA"), day="2027-01-13")
    arm()
    for hhmm in ("15:45", "15:46"):
        assert tick(broker, hhmm, paper=paper)["entries"] == "paper_scan_missing"
    assert broker.placed == [] and reasons("no_selection") == [(None, "paper_scan_missing")]


def test_the_paper_ledger_is_never_open_during_a_broker_call_nor_written(broker, paper, monkeypatch):
    paper(row("AAA"))
    arm()
    before = Path(paper.path).read_bytes()
    opened, still_open = [], []
    real_open, real_quotes = live_tick._core_db.connect_ro, broker.rest_quotes

    def tracked(path):
        opened.append(real_open(path))
        return opened[-1]

    def is_open(conn):
        try:
            conn.total_changes  # noqa: B018 -- raises once the connection is closed
            return True
        except sqlite3.ProgrammingError:
            return False

    def quotes(**kw):
        still_open.append([c for c in opened if is_open(c)])
        return real_quotes(**kw)

    monkeypatch.setattr(live_tick._core_db, "connect_ro", tracked)
    monkeypatch.setattr(broker, "rest_quotes", quotes)
    tick(broker, paper=paper)
    assert opened and still_open == [[]]
    assert Path(paper.path).read_bytes() == before


def test_a_later_twin_is_journaled_and_not_traded(broker, paper):
    paper(row("AAA"))
    arm()
    tick(broker, paper=paper)
    paper(row("BBB"))
    tick(broker, "15:46", paper=paper)
    tick(broker, "15:58", paper=paper)
    assert reasons("refused") == [("BBB", "after_selection")] and len(broker.placed) == 1


def test_before_select_at_nothing_is_read_from_paper(broker, paper):
    paper(row("AAA"))
    arm()
    assert tick(broker, "15:44", paper=paper)["entries"] == "before_select_at"
    assert journal() == []


def test_nothing_enters_at_the_cutoff_and_working_entries_are_due_a_cancel(broker, paper):
    paper(row("AAA"))
    arm()
    order = {
        "client_id": "ern.e.BBB.20270114.0.300",
        "broker_order_id": "9",
        "side": "entry",
        "symbol": "BBB",
        "session_date": DAY,
        "limit_price": 3.0,
        "worst_case": 700.0,
        "state": "live",
    }
    conn = live_db.connect()
    live_db.save_order(conn, order)
    conn.close()
    broker.states["9"] = {"status": "Live"}
    assert tick(broker, "15:57", paper=paper)["entries"] == "past_entry_cutoff"
    assert broker.placed == [] and reasons("cancel_entry") == [("BBB", "entry_cutoff")]


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (None, "leg_unquoted"),
        ((2.1, 2.0), "leg_crossed"),
        ((0.0, 0.0), "leg_unquoted"),
        ((1.0, 1.2), "credit_below_floor"),
    ],
)
def test_a_quote_that_cannot_carry_the_entry_refuses_it(broker, paper, bad, reason):
    paper(row("AAA"))
    arm()
    broker.bad["AAA   270115C00110000"] = bad
    tick(broker, paper=paper)
    assert broker.placed == [] and reasons("entry_refused") == [("AAA", reason)]
    broker.bad.clear()
    tick(broker, "15:46", paper=paper)
    assert len(broker.placed) == 1  # the market came back, so the pick is taken


def test_the_caps_are_read_again_before_each_entry(broker, paper):
    paper(row("AAA"), row("BBB"))
    arm()
    broker.bad["AAA   270115C00110000"] = broker.bad["BBB   270115C00110000"] = None
    tick(broker, paper=paper)
    broker.bad.clear()
    tick(broker, "15:46", paper=paper, cfg=config(max_positions=1))
    assert len(broker.placed) == 1 and ("BBB", "position_cap") in reasons("entry_refused")


def test_a_kill_block_refuses_the_entry(broker, paper):
    conn = live_db.connect()
    lost = {
        "order_id": "L",
        "symbol": "OLD",
        "expiration": DAY,
        "entry_credit": 1.0,
        "strategy": "iron_condor",
    }
    closed_at = at("10:00", "2027-01-12").timestamp()
    live_db.save_trade(
        conn,
        {**lost, "opened_at": closed_at - 1, "closed_at": closed_at, "status": "closed", "pnl": -1600.0,
         "entry_cost": 5.0, "exit_cost": 5.0},
    )  # fmt: skip
    conn.close()
    paper(row("AAA"))
    arm()
    tick(broker, paper=paper)
    assert broker.placed == [] and reasons("entry_refused") == [("AAA", "kill_criteria")]
    assert killcriteria.latched("earnings")


def test_a_brokers_refusal_is_kept_with_the_account_masked(broker, paper):
    paper(row("AAA"))
    arm()
    broker.refusal = f"account {ACCOUNT} may not trade this"
    tick(broker, paper=paper)
    [d] = journal("entry_refused")
    assert d["reason"] == "broker_refused" and d["detail"]["error"] == "account ****1234 may not trade this"


# --------------------------------------------------------------------------- the arm and the gates
def test_flat_and_unarmed_asks_the_broker_nothing(broker):
    assert tick(broker)["skipped"] == "flat_and_unarmed" and broker.calls == []


@pytest.mark.parametrize(("day", "hhmm"), [("2027-01-13", "10:00"), (DAY, "16:00")])
def test_a_stale_or_finished_arm_is_removed_before_any_read(broker, day, hhmm):
    arm(day)
    out = tick(broker, hhmm)
    assert out.get("disarmed") is True and live_loop.arm_date() is None and broker.calls == []


def stand(day="2027-01-11"):
    stamp = {"persists": True, "dry_run": True}
    live.write_arm_record("earnings", date=day, at=f"{day}T09:00:00-05:00", armed_by="test", stamp=stamp)


def test_a_standing_arm_enters_on_a_later_day_and_outlives_the_close(broker, paper):
    paper(row("AAA"))
    stand()
    cfg = config(arm_persists=True)
    assert tick(broker, cfg=cfg, paper=paper)["armed_today"] is True and len(broker.placed) == 1
    broker.calls.clear()
    out = tick(broker, "16:00", cfg=cfg, paper=paper)
    assert out["armed_today"] is False and "disarmed" not in out and broker.calls == []
    assert live_loop.arm_date() == "2027-01-11" and len(broker.placed) == 1
    assert tick(broker, "10:00", day=NEXT, cfg=cfg)["armed_today"] is True


@pytest.mark.parametrize(
    ("live_keys", "day", "reason"),
    [
        ({"arm_persists": False}, "2027-01-11", "record_not_today"),
        ({"arm_persists": True, "dry_run": False}, "2027-01-11", "dry_run_went_live"),
        ({"arm_persists": True, "dry_run": False}, DAY, "dry_run_went_live"),
        ({"arm_persists": True, "enabled": False}, "2027-01-11", "switched_off"),
        ({"arm_persists": True, "gate0_confirmed": ""}, "2027-01-11", "switched_off"),
    ],
)
def test_a_standing_arm_ends_when_a_person_changes_what_it_was_given_for(broker, live_keys, day, reason):
    stand(day)
    out = tick(broker, "10:00", cfg=config(**live_keys))
    assert out.get("disarmed") is True and live_loop.arm_date() is None and broker.calls == []
    assert live.arm_events("earnings")[-1]["reason"] == reason


def test_a_bad_limit_or_an_unreadable_suite_config_does_not_end_a_standing_arm(broker):
    stand()
    tick(broker, "10:00", cfg=config(arm_persists=True, max_trade_dollars=None))
    home.config_path().write_text("{", encoding="utf-8")
    tick(broker, "10:01", cfg=config(arm_persists=True))
    assert live_loop.arm_date() == "2027-01-11"


@pytest.mark.parametrize("why", ["unarmed", "halted", "half_day", "no_limits"])
def test_entries_stop_and_exits_do_not(broker, paper, why):
    """Each entry-only gate, closed while a position is held whose profit target is met."""
    day = "2026-12-24" if why == "half_day" else DAY
    paper(row("AAA", opened_at=at("10:00", day).timestamp()), day=day)
    hold(broker, "BBB", opened_at=at("15:46", "2026-12-23").timestamp())
    if why != "unarmed":
        arm(day)
    if why == "halted":
        home.halt_flag_path().parent.mkdir(parents=True, exist_ok=True)
        home.halt_flag_path().touch()
    cfg = config(select_at="10:00", max_positions=None if why == "no_limits" else 3)
    broker.quotes = {"Sell": (0.45, 0.55), "Buy": (0.0, 0.05)}
    out = tick(broker, "10:30", day, cfg=cfg, paper=paper)
    assert (
        out.get("entries") == "gates_unmet" and journal("entry", day) == [] and journal("selected", day) == []
    )
    assert [d["symbol"] for d in journal("close", day)] == ["BBB"]


def test_a_blocking_gate_reads_no_broker_and_calls_a_held_position_critical(broker):
    cfg = config(enabled=False)
    arm()
    assert tick(broker, cfg=cfg).get("skipped") == "gates_unmet"
    assert broker.calls == [] and not Path(live_db.ledger_path()).exists()
    hold(broker)
    tick(broker, cfg=cfg)
    tick(broker, "15:46", cfg=cfg)
    [c] = live_loop.status(cfg, when=at("15:47"))["criticals_today"]
    assert broker.calls == [] and "unmanaged: live.enabled" in c["message"]


def test_a_ledger_that_cannot_be_read_stops_the_tick(broker):
    path = Path(live_db.ledger_path())
    path.parent.mkdir(parents=True)
    path.write_text("not a database", encoding="utf-8")
    arm()
    out = tick(broker)
    assert (out["ok"], out["skipped"], broker.calls) == (False, "ledger_unreadable", [])


# --------------------------------------------------------------------------- reconcile
def test_an_order_of_ours_the_ledger_lacks_stops_entries(broker, paper):
    paper(row("AAA"))
    arm()
    broker.working = [{"order_id": 7, "external_identifier": "ern.e.AAA.20270114.0.300"}]
    assert tick(broker, paper=paper)["stops"] == ["orphaned_orders"]
    assert broker.placed == [] and len(live_loop.status(config(), when=at("15:46"))["orphaned_orders"]) == 1


def test_another_modules_order_is_left_alone(broker, paper):
    paper(row("AAA"))
    arm()
    broker.working = [
        {"order_id": 7, "external_identifier": "ldr.b.AAA"},
        {"order_id": 8, "external_identifier": None},
    ]
    assert tick(broker, paper=paper)["stops"] == [] and len(broker.placed) == 1
    assert ledger("SELECT * FROM live_orders") == []


def test_the_tick_publishes_its_order_ids_for_the_fill_alerts(broker):
    """`live-fill-alerts` names an order by the loop that published it."""
    conn = live_db.connect()
    live_db.save_order(
        conn,
        {
            "client_id": "ern.c.AAA",
            "broker_order_id": "71",
            "side": "close",
            "symbol": "AAA",
            "session_date": DAY,
            "limit_price": 1.0,
            "state": "filled",
            "final": 1,
        },
    )
    conn.close()
    arm()
    tick(broker)
    published = home.state_dir() / "live_known_orders" / "earnings.json"
    assert json.loads(published.read_text(encoding="utf-8"))["order_ids"] == ["71"]


def test_a_sweep_that_cannot_read_stops_every_order(broker, paper):
    paper(row("AAA"))
    arm()
    hold(broker, "BBB", opened_at=at("15:46", "2027-01-13").timestamp())
    broker.working = None
    broker.quotes = {"Sell": (0.45, 0.55), "Buy": (0.0, 0.05)}
    out = tick(broker, paper=paper)
    assert out["stops"] == ["orphan_sweep_unreadable"] and broker.placed == [] and out["marks_written"] == 1
    assert events()[-1][2] == "orders_unknown"


@pytest.mark.parametrize("missing", ["short", "all", "unreadable"])
def test_a_position_the_broker_does_not_hold_stops_entries_and_its_close(broker, paper, missing):
    paper(row("AAA"))
    arm()
    hold(broker, "BBB", opened_at=at("15:46", "2027-01-13").timestamp())
    broker.held = {"short": broker.held[1:], "all": [], "unreadable": None}[missing]
    out = tick(broker, paper=paper)
    assert broker.placed == [] or missing == "unreadable"
    assert journal("entry") == []
    if missing == "unreadable":
        assert out["stops"] == ["positions_unreadable"]
        return
    assert out["stops"] == ["position_needs_review"] and events() == [
        ("hold", "needs_review", "needs_review")
    ]
    status = live_loop.status(config(), when=at("15:46"))
    assert len(status["criticals_today"]) == 1 and status["positions"][0]["needs_review"]


def test_more_of_a_contract_than_ours_is_not_a_mismatch(broker):
    hold(broker)
    broker.held += [dict(p) for p in broker.held]
    assert tick(broker, "10:00")["stops"] == []


# --------------------------------------------------------------------------- exits
def test_a_position_on_target_is_closed_and_the_close_walks_every_tick(broker):
    hold(broker)
    broker.quotes = {"Sell": (0.45, 0.55), "Buy": (0.0, 0.05)}
    for hhmm in ("10:00", "10:01"):
        tick(broker, hhmm, NEXT)
    broker.quotes = {"Sell": SHORT, "Buy": LONG}  # back to a hold: the close is still worked
    tick(broker, "10:02", NEXT)
    closes = journal("close", NEXT)
    prices = [c["detail"]["price"] for c in closes]
    assert [c["detail"]["step"] for c in closes] == [0, 1, 2]
    assert prices[0] < prices[1] < prices[2]
    assert len({s["external_identifier"] for s in broker.placed}) == 3
    assert all(s["price_effect"] == "debit" for s in broker.placed)
    assert {leg["action"] for leg in broker.placed[0]["legs"]} == {"Buy to Close", "Sell to Close"}


def test_a_position_with_no_reason_to_close_is_marked_and_held(broker):
    hold(broker)
    broker.quotes = {"Sell": (1.6, 1.7), "Buy": (0.45, 0.55)}
    out = tick(broker, "10:00", NEXT)
    [mark] = ledger("SELECT * FROM position_marks")
    assert (mark["usable"], mark["source"], out["intents"]) == (1, "rest", 0)
    assert events() == [("hold", "working", None)]


def test_the_expiry_close_starts_at_the_natural_price(broker):
    hold(broker)
    tick(broker, "15:20", NEXT)
    [c] = journal("close", NEXT)
    assert (c["reason"], c["detail"]["forced"], c["detail"]["price"]) == ("expiry_close", True, 3.2)


def test_a_wide_market_holds_the_close_for_the_policys_patience(broker):
    hold(broker)
    broker.quotes = {"Sell": (0.2, 0.7), "Buy": (0.0, 0.05)}
    for hhmm in ("10:00", "10:29"):
        tick(broker, hhmm, NEXT)
    assert broker.placed == [] and {e[2] for e in events()} == {"spread_too_wide"}
    for hhmm in ("10:30", "10:31"):
        tick(broker, hhmm, NEXT)
    assert len(broker.placed) == 2


def test_nothing_closes_before_the_execution_window(broker):
    hold(broker)
    broker.quotes = {"Sell": (0.45, 0.55), "Buy": (0.0, 0.05)}
    tick(broker, "09:35", NEXT)
    assert broker.placed == [] and events()[-1][2] == "before_exec_window"
    tick(broker, "09:20", NEXT)
    assert len(events()) == 1  # before the open there is no market to mark


def test_a_position_past_its_expiry_waits_for_a_person(broker):
    hold(broker)
    tick(broker, "10:00", "2027-01-19")
    assert broker.placed == [] and events() == [("hold", "legs_expired", "needs_review")]
    assert "does not settle" in reasons("critical", "2027-01-19")[0][1]


def test_an_unpriced_position_is_held_and_says_why(broker):
    hold(broker)
    broker.bad["AAA   270115C00110000"] = None
    tick(broker, "10:00", NEXT)
    [mark] = ledger("SELECT * FROM position_marks")
    assert mark["usable"] == 0 and events()[0][2] == "unusable_mark"


# --------------------------------------------------------------------------- the source
def live_sends(source: str) -> list[int]:
    """Lines where `place`, `replace` or a cancel is called with anything but a literal False for live."""
    out = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        name, args = node.func.attr, [*node.args, *(k.value for k in node.keywords)]
        broker = "broker" in ast.unparse(node.func.value)
        dry = any(isinstance(a, ast.Constant) and a.value is False for a in args)
        if broker and (name == "cancel" or (name in ("place", "replace") and not dry)):
            out.append(node.lineno)
    return out


def test_no_call_site_can_send_an_order():
    for path in Path(live_tick.__file__).parent.glob("live_*.py"):
        assert live_sends(path.read_text(encoding="utf-8")) == [], path.name


@pytest.mark.parametrize(
    "line",
    [
        "broker.place(s, True)",
        "t.broker.replace(i, s, live)",
        "t.broker.cancel(i)",
        "broker.place(s, live=x)",
    ],
)
def test_the_scan_catches_a_live_send(line):
    assert live_sends(line) == [1]


@pytest.mark.parametrize(
    "rule, due", [(None, [("BBB", "halted")]), ("cancel", [("BBB", "halted")]), ("keep", [])]
)
def test_a_halt_calls_for_the_cancel_of_a_working_entry_unless_told_to_keep_it(broker, paper, rule, due):
    arm()
    cfg = config()
    cfg["live"].pop("on_halt", None)
    if rule:
        cfg["live"]["on_halt"] = {"resting_entries": rule}
    order = {
        "client_id": "ern.e.BBB.20270114.0.300",
        "broker_order_id": "9",
        "side": "entry",
        "symbol": "BBB",
        "session_date": DAY,
        "limit_price": 3.0,
        "worst_case": 700.0,
        "state": "live",
    }
    conn = live_db.connect()
    live_db.save_order(conn, order)
    conn.close()
    broker.states["9"] = {"status": "Live"}
    tick(broker, "15:46", cfg=cfg, paper=paper)
    assert reasons("cancel_entry") == []  # no halt, no cancel
    home.halt_flag_path().parent.mkdir(parents=True, exist_ok=True)
    home.halt_flag_path().touch()
    tick(broker, "15:47", cfg=cfg, paper=paper)
    assert reasons("cancel_entry") == due and broker.placed == []

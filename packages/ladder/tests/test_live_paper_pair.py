"""The ladder's Alpaca paper pair: its tick, stages, order ids, part fills, fees and `--check`.

Every test runs the real command line, tick and adapter over a fake Alpaca, so what reached the broker is
read from its requests and never from the loop's own account of itself."""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import keyring
import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "core" / "tests"))
from broker_harness import AlpacaHarness
from cherrypick.core import alpaca
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from cherrypick.core.alpaca import fees as alpaca_fees
from cherrypick.core.clock import ET
from test_live_pairs import OWN, PAIR, main_again, pair_config, suite  # noqa: F401 -- fixtures
from test_live_tick import DAY

from cherrypick.ladder import live_account, live_loop, live_tick, orders, paper_pair, provider

NEXT = "2026-11-24"
BUY1, BUY2 = "ldr.b.TQQQ.20261123.1.3x9300", "ldr.b.TQQQ.20261123.2.3x8649"
SELL1 = "ldr.s.session-TQQQ-2026-11-23-1.3x9672"


class ShareAlpaca(AlpacaHarness):
    """`AlpacaHarness` for share orders: fills move the shares held, and a client id works once."""

    clock = f"{DAY}T10:30:00-05:00"
    hold_cancels = False  # a cancel is taken and left pending, as Alpaca does at the session's end

    def _answer(self, method, path, params, sent):
        order = self.orders.get(path.rsplit("/", 1)[1]) if method == "DELETE" else None
        if order is None or order["status"] not in ("new", "partially_filled"):
            return super()._answer(method, path, params, sent)
        self.cancelled.append(order["id"])
        order["status"] = "pending_cancel" if self.hold_cancels else "canceled"
        return 204, None

    def _submit(self, sent):
        if any(o["client_order_id"] == sent["client_order_id"] for o in self.orders.values()):
            return 422, {"code": 40010001, "message": "client_order_id must be unique"}
        return super()._submit(sent)

    def of(self, client_id):
        return next(o for o in self.orders.values() if o["client_order_id"] == client_id)

    def trade(self, client_id, price, qty=None, status="filled"):
        o = self.of(client_id)
        qty = int(o["qty"]) if qty is None else qty
        o.update(status=status, filled_qty=str(qty), filled_avg_price=str(price), filled_at=self.clock)
        self.shares(o["symbol"], qty if o["side"] == "buy" else -qty)

    def shares(self, symbol, change):
        now = change + sum(int(p["qty"]) for p in self.held if p["symbol"] == symbol)
        self.held = [p for p in self.held if p["symbol"] != symbol]
        if now:
            self.held.append({"symbol": symbol, "qty": str(now), "side": "long", "asset_class": "us_equity"})

    def ids(self, side=None):
        return [
            self.orders[o]["client_order_id"]
            for o in self.submitted
            if side in (None, self.orders[o]["side"])
        ]

    def resting(self, side):
        working = [o for o in self.orders.values() if o["status"] == "new"]
        return [o["client_order_id"] for o in working if o["side"] == side]


class Pair:
    def __init__(self, home, monkeypatch, cache):
        self.home, self.cache, self.api = home, cache, ShareAlpaca(monkeypatch)
        self.patch, self.entry = monkeypatch, {**OWN, "max_open_lots": 2}
        self.base, self.now = pair_config(), None
        self.path = home / "ladder-test.json"
        self.at("09:00")

    def at(self, clock, day=DAY):
        self.now = datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=ET)
        self.api.clock = self.now.isoformat()
        for module in (live_loop, live_tick, paper_pair):
            self.patch.setattr(module, "now_et", lambda: self.now)
        self.cache.summary("TQQQ", day, prev_day_close=100.0)
        self.cache.quote("TQQQ", 95.0, 95.1)

    def run(self, capsys, *argv, login=PAIR):
        self.path.write_text(json.dumps({**self.base, "live_accounts": {PAIR: self.entry}}), encoding="utf-8")
        capsys.readouterr()
        code = live_loop.main(["--config", str(self.path), *argv, *(["--login", login] if login else [])])
        return code, json.loads(capsys.readouterr().out)

    def ledger(self, stage="trial"):
        folder = _home.home() / "data" / "ladder" / PAIR
        return (folder if stage == "on" else folder / stage) / "live_trades.db"

    def rows(self, table="ladder_positions", stage="trial", where="1"):
        with sqlite3.connect(self.ledger(stage)) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY id")]

    @property
    def sent(self):
        return [(m, p) for m, p, _, _ in self.api.requests if m != "GET"]


@pytest.fixture
def pair(managed_home, monkeypatch, cache, capsys):
    store = {("cherrypick-alpaca", "production:account_number"): AlpacaHarness.ACCOUNT}
    monkeypatch.setattr(keyring, "get_password", lambda s, e: store.get((s, e)))
    monkeypatch.setattr(provider, "stream_cache_path", lambda config: cache.path)
    monkeypatch.setattr(alpaca, "CANCEL_WAITS_SECONDS", ())
    p = Pair(managed_home, monkeypatch, cache)
    monkeypatch.setitem(alpaca.AlpacaBroker.__init__.__kwdefaults__, "get_session", lambda: p.api.client)

    def tick(clock=None, day=DAY, **entry):
        p.entry.update(entry)
        if clock:
            p.at(clock, day)
        return p.run(capsys, "--once")[1]

    p.tick = tick
    p.ask = lambda *argv, **kw: p.run(capsys, *argv, **kw)

    def open_lot(**entry):
        """One buy filled whole, its sell resting."""
        tick("09:00", max_open_lots=1, **entry)
        [bought] = p.api.ids("buy")
        p.api.trade(bought, 93.0)
        tick("09:01")
        assert len(p.api.resting("sell")) == 1

    p.open_lot = open_lot
    return p


# --------------------------------------------------------------------------- the arm
@pytest.mark.parametrize("stage", ["dry_run", "trial", "on"])
@pytest.mark.parametrize("record", [None, {"date": DAY}, {"date": "2026-11-20"}, {"persists": True}])
def test_the_real_arm_record_is_never_touched(pair, monkeypatch, stage, record):
    path = _live.arm_record_path("ladder")
    if record:
        _live.write_arm_record("ladder", date=record.get("date", DAY), at="t", armed_by="test")
        path.write_text(json.dumps({**json.loads(path.read_text()), **record}), encoding="utf-8")
    before = path.read_bytes() if record else None

    def never(*a, **k):
        raise AssertionError("a paper pair read or removed the real account's arm")

    for name in ("arm_record", "arm_stamp_date", "uninstall_task"):
        monkeypatch.setattr(live_loop, name, never)
    pair.entry.update(stage=stage, start_date=DAY)
    for clock in ("07:00", "09:00", "20:00", "20:05"):
        assert pair.tick(clock)["ok"] is True
    pair.tick("20:06", enabled=False)
    pair.ask("--status")
    assert (path.read_bytes() if path.exists() else None) == before


def test_only_a_pair_runs_unarmed(pair, monkeypatch):
    pair.tick()
    assert pair.api.ids() == [f"{BUY1}.t", f"{BUY2}.t"]
    for verb in (["--arm", "--confirm", "YES"], ["--install-task"], ["--disarm"]):
        code, said = pair.ask(*verb)
        assert code == 1 and "no arm" in said["error"]
    assert not _live.arm_record_path("ladder").exists()

    # The real account, the same minute, every gate met but the arm: nothing is planned.
    from test_live_tick import ACCOUNT, FakeBroker

    live_account.activate(None)
    fake = FakeBroker()
    out = live_tick.run_once(
        pair.base, broker=fake, cache_path=pair.cache.path, when=pair.now, designated=ACCOUNT
    )
    assert out["armed_today"] is False and fake.calls == []


def test_the_orders_alpaca_is_sent(pair):
    pair.open_lot()
    bodies = [b for m, p, _, b in pair.api.requests if m == "POST"]
    share = {"type": "limit", "extended_hours": True, "symbol": "TQQQ", "qty": "3"}
    assert bodies == [
        {**share, "time_in_force": "day", "side": "buy", "limit_price": "93.0",
         "client_order_id": f"{BUY1}.t"},
        {**share, "time_in_force": "gtc", "side": "sell", "limit_price": "96.72",
         "client_order_id": f"{SELL1}.t"},
    ]  # fmt: skip


# --------------------------------------------------------------------------- the other gates
def _halt(p):
    flag = Path(live_loop.halt_flag_path())
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("stop")


def _module_off(p):
    doc = json.loads((_home.home() / "config.json").read_text())
    doc["modules"]["ladder"]["enabled"] = False
    (_home.home() / "config.json").write_text(json.dumps(doc))


@pytest.mark.parametrize(
    "change",
    [
        _halt,
        _module_off,
        lambda p: p.entry.update(enabled=False),
        lambda p: p.entry.update(gate0_confirmed=""),
        lambda p: p.entry.update(stage="on", start_date="2026-11-24"),
        lambda p: p.entry.update(stage="on"),
        lambda p: p.entry.update(stage="dry_run"),
        lambda p: p.entry.update(drawdown_breaker_frac=0.001) or p.cache.quote("TQQQ", 90.0, 90.1),
    ],
    ids=["halt", "module", "enabled", "gate0", "before-start", "no-start", "stage-back", "breaker"],
)
def test_what_stops_buys_leaves_the_sells(pair, change):
    pair.open_lot()
    pair.tick("09:02", max_open_lots=2)
    assert pair.api.resting("buy") == [f"{BUY2}.t"]
    pair.api.of(f"{SELL1}.t")["status"] = "expired"  # the lot's sell is missing too
    pair.at("09:03")
    change(pair)
    pair.tick()
    assert pair.api.resting("buy") == [] and pair.api.of(f"{BUY2}.t")["status"] == "canceled"
    assert pair.api.resting("sell") == [f"{SELL1}.t.r1"]
    pair.tick()
    assert pair.api.resting("sell") == [f"{SELL1}.t.r1"] and pair.api.resting("buy") == []


def test_a_half_day_stops_buys_and_leaves_the_sells(pair):
    pair.open_lot()
    day = "2026-11-27"
    pair.api.of(f"{SELL1}.t")["status"] = "expired"
    pair.tick("09:00", day, max_open_lots=2)
    assert pair.api.resting("sell") == [f"{SELL1}.t.r1"] and len(pair.api.ids("buy")) == 1


@pytest.mark.parametrize(
    ("change", "gate"),
    [
        (lambda p: p.patch.setattr(keyring, "get_password", lambda s, e: None), "account.designated"),
        (lambda p: p.entry.update(arm="nobody"), "live.arm"),
        (lambda p: p.entry.update(lot_dollars=0), "live.limits"),
        (lambda p: p.base.update(two=True), "pair.account"),
    ],
)
def test_what_stops_everything(pair, change, gate, monkeypatch):
    pair.open_lot()
    before = len(pair.api.requests)
    pair.api.of(f"{SELL1}.t")["status"] = "expired"
    change(pair)
    if gate == "pair.account":
        monkeypatch.setattr(live_account, "shared_account_problem", lambda c, n: "two pairs, one account")
    out = pair.tick("09:02")
    assert gate in out["unmet_gates"] and len(pair.api.requests) == before


def test_a_second_pair_waits_for_one_switched_off_that_still_holds(pair):
    """They are one Alpaca account: the new one would take the old one's shares and orders for its own."""
    pair.open_lot()
    pair.entry.update(enabled=False)
    cfg = {**pair.base, "live_accounts": {PAIR: pair.entry, "alpaca.paper-two": {**OWN}}}
    assert PAIR in live_account.shared_account_problem(cfg, "alpaca.paper-two")
    assert live_account.shared_account_problem(cfg, PAIR) is None  # its lot still needs its sell
    pair.api.trade(f"{SELL1}.t", 96.72)
    pair.tick("09:02")
    assert live_account.shared_account_problem(cfg, "alpaca.paper-two") is None


# --------------------------------------------------------------------------- stages
@pytest.mark.parametrize("stage", ["dry_run", "trial", "on"])
def test_each_stage_writes_its_own_files(pair, stage):
    pair.tick("09:00", stage=stage, start_date=DAY)
    tag = ".t" if stage == "trial" else ""
    assert pair.api.ids() == ([] if stage == "dry_run" else [BUY1 + tag, BUY2 + tag])
    root = _home.home() / "data" / "ladder"
    files = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
    account = {f"{PAIR}/{f}" for f in ("live_held.json", "live_once.lock", "live_broker_health.json")}
    folder = PAIR if stage == "on" else f"{PAIR}/{stage}"
    own = ("live_trades.db", "live_trades.db-wal", "live_trades.db-shm", "ticks.jsonl",
           "live_orphans.json", "live_checks.json")  # fmt: skip
    assert files - account <= {f"{folder}/{f}" for f in own}


def test_a_dry_run_ledger_sends_nothing_whatever_the_loop_decides(pair, monkeypatch):
    """The adapter's own refusal, with the executor told to send."""
    pair.entry.update(stage="dry_run")
    real = orders.Executor
    monkeypatch.setattr(orders, "Executor", lambda broker, dry_run, log: real(broker, dry_run=False, log=log))
    said, place = [], live_tick.PaperAdapter.place
    monkeypatch.setattr(
        live_tick.PaperAdapter, "place",
        lambda self, spec, live: said.append((live, answer := place(self, spec, live))) or answer,
    )  # fmt: skip
    pair.tick()
    assert pair.sent == []
    refused = [answer for live, answer in said if live]
    assert refused and all("sends no order" in str(a["unmet_gates"]) for a in refused)


def test_a_dry_run_builds_each_order_and_says_nobody_checked_it(pair):
    out = pair.tick("09:00", stage="dry_run")
    assert pair.sent == [] and out["dry_run"] is True
    [first, *_] = pair.rows("ladder_decisions", "dry_run", "mode = 'dry_run'")
    validation = json.loads(first["detail"])["validation"]
    assert validation["ok"] is True and validation["built_only"] is True


def test_on_buys_at_once_and_never_takes_a_trial_order(pair):
    pair.open_lot()
    out = pair.tick("09:02", stage="on", start_date=DAY)
    assert list(out["left_behind"]) == ["trial"]
    assert pair.api.ids("buy") == [f"{BUY1}.t", BUY1]
    assert [r["client_id"] for r in pair.rows("ladder_orders", "on")] == [BUY1]
    pair.api.trade(f"{SELL1}.t", 96.72)
    pair.tick("09:03")
    assert [r["status"] for r in pair.rows()] == ["closed"] and pair.rows(stage="on") == []
    assert "left_behind" in pair.tick("09:04") and pair.tick("09:05")["left_behind"] == {}


@pytest.mark.parametrize("change", [{"stage": "dry_run"}, {"stage": "on"}, {"enabled": False}])
def test_a_trial_lot_s_sell_still_moves(pair, change):
    """The lot's target steps down as it ages: the old sell is cancelled and a new one placed, though the
    config no longer names the stage that bought it."""
    pair.base["arms"]["aging"] = {"entry": "session", "target": "decay"}
    pair.open_lot(arm="aging")
    [old] = pair.api.resting("sell")
    late = (date.fromisoformat(DAY) + timedelta(days=36)).isoformat()
    pair.tick("09:00", late, **change)
    pair.tick("09:01", late)
    [new] = pair.api.resting("sell")
    assert pair.api.of(old)["status"] == "canceled" and new != old and new.endswith(".t")
    assert len([i for i in pair.api.ids("buy") if i.endswith(".t")]) == 1


# --------------------------------------------------------------------------- ids used once
def test_a_buy_wanted_again_goes_out_under_a_new_id(pair):
    pair.tick("09:00", max_open_lots=1)
    _halt(pair)
    pair.tick("09:01")
    pair.tick("09:02")
    assert pair.api.resting("buy") == []
    Path(live_loop.halt_flag_path()).unlink()
    pair.tick("09:03")
    assert pair.api.resting("buy") == [f"{BUY1}.t.r1"]
    [row] = pair.rows("ladder_orders", where="final = 0")
    assert row["client_id"] == f"{BUY1}.t.r1" and row["state"] in ("working", "live")
    pair.tick("09:04")
    assert pair.api.ids() == [f"{BUY1}.t", f"{BUY1}.t.r1"]


def test_a_sell_ended_on_an_earlier_day_goes_out_under_a_new_id(pair):
    pair.open_lot()
    pair.api.of(f"{SELL1}.t")["status"] = "expired"
    pair.tick("07:00", NEXT)  # before the ladder's day: the end is recorded and nothing is placed
    assert pair.api.ids("sell") == [f"{SELL1}.t"]
    pair.tick("09:00", "2026-11-25")
    assert pair.api.resting("sell") == [f"{SELL1}.t.r1"]
    assert [o["client_id"] for o in pair.rows("ladder_orders", where="final = 0 AND side = 'sell'")] == (
        pair.api.resting("sell")
    )


def test_a_sell_that_keeps_ending_stops_after_three_a_day(pair):
    pair.open_lot()
    for minute in range(2, 9):
        for client_id in pair.api.resting("sell"):
            pair.api.of(client_id)["status"] = "rejected"
        pair.tick(f"09:0{minute}")
    assert len(pair.api.ids("sell")) == orders.MAX_SELL_ATTEMPTS


# --------------------------------------------------------------------------- part fills
def test_a_buy_that_ended_part_filled_is_a_smaller_lot(pair):
    pair.tick("09:00", max_open_lots=1)
    pair.api.trade(f"{BUY1}.t", 93.0, qty=2, status="canceled")
    pair.tick("09:01")
    [lot] = pair.rows()
    assert (lot["quantity"], lot["entry_value"], lot["status"]) == (2, -186.0, "open")
    [sell] = [b for m, _, _, b in pair.api.requests if m == "POST" and b["side"] == "sell"]
    assert sell["qty"] == "2"
    assert pair.rows("ladder_decisions", where="mode = 'alert' AND reason = 'partial_buy'")


def test_a_sell_that_ended_part_filled_waits_for_a_person(pair):
    pair.open_lot()
    pair.api.trade(f"{SELL1}.t", 96.72, qty=1, status="canceled")
    for clock in ("09:02", "09:03"):
        pair.tick(clock)
    [lot] = pair.rows()
    assert lot["status"] == "open" and lot["exit_reason"] == live_tick.REVIEW_MARK
    assert pair.api.ids("sell") == [f"{SELL1}.t"]


def test_a_working_part_fill_of_a_sell_changes_nothing(pair):
    pair.open_lot()
    before = pair.rows()
    pair.api.trade(f"{SELL1}.t", 93.0, qty=1, status="partially_filled")
    sent = len(pair.sent)
    for clock in ("09:02", "09:03", "09:04", "09:05", "09:06"):
        pair.tick(clock)
    assert pair.rows() == before and len(pair.sent) == sent
    [order] = pair.rows("ladder_orders", where="side = 'sell'")
    assert order["filled_shares"] is None and order["part_filled_at"] is None


def part_fill(pair, qty=2):
    """Two buys rest and the first is part-filled, seen at 09:01."""
    pair.tick("09:00", max_open_lots=2)
    pair.api.trade(f"{BUY1}.t", 93.0, qty=qty, status="partially_filled")
    pair.api.of(f"{BUY1}.t")["filled_at"] = None
    pair.tick("09:01")


def test_a_part_filled_buy_loses_its_rest_and_its_shares_get_a_sell(pair):
    part_fill(pair)
    pair.tick("09:02")
    assert pair.api.cancelled == [] and pair.rows() == []
    pair.tick("09:03")
    assert pair.api.cancelled == [pair.api.of(f"{BUY1}.t")["id"]] and pair.api.ids("sell") == []
    pair.tick("09:04", max_open_lots=5, max_open_lots_total=5)
    [lot] = pair.rows()
    assert (lot["quantity"], lot["buy_price"], lot["entry_value"]) == (2, 93.0, -186.0)
    [sell] = [o for o in pair.api.orders.values() if o["side"] == "sell"]
    assert (sell["qty"], sell["status"]) == ("2", "new")
    pair.tick("09:05")
    # The level went out once: no second id for it, and nothing for the missing share.
    assert [i for i in pair.api.ids("buy") if ".20261123.1." in i] == [f"{BUY1}.t"]
    assert [i for i in pair.api.ids("buy") if ".20261123.2." in i] == [f"{BUY2}.t"]
    assert len(pair.api.ids("sell")) == 1 and len(pair.api.cancelled) == 1
    # Alpaca's "not confirmed" for an order that filled in part is not a refusal.
    assert pair.rows("ladder_decisions", where="mode = 'refused'") == []
    [row] = pair.rows("ladder_decisions", where="reason LIKE 'cancel buy%'")
    assert row["mode"] == "order" and json.loads(row["detail"])["reason"] == "part_filled"
    assert pair.rows("ladder_orders", where=f"client_id = '{BUY1}.t'")[0]["cancel_requested_at"]


def test_a_pending_cancel_is_asked_once_and_ends_in_a_lot(pair):
    pair.api.hold_cancels = True
    part_fill(pair)
    for clock in ("09:03", "09:04", "09:05", "09:06"):
        pair.tick(clock)
    order = pair.api.of(f"{BUY1}.t")
    assert [m for m, _ in pair.sent].count("DELETE") == 1 and pair.rows() == []
    assert pair.rows("ladder_decisions", where="mode = 'refused'") == []
    order.update(status="filled", filled_qty="3", filled_at=pair.api.clock)  # the rest filled first
    pair.api.shares("TQQQ", 1)
    pair.tick("09:07")
    assert [x["quantity"] for x in pair.rows()] == [3] and pair.api.ids("sell") == [f"{SELL1}.t"]


def test_a_session_end_cancel_left_pending_is_asked_once(pair):
    pair.api.hold_cancels = True
    pair.tick("09:00", max_open_lots=1)
    for clock in ("20:00", "20:01", "20:02"):
        pair.tick(clock)
    assert [m for m, _ in pair.sent].count("DELETE") == 1
    assert len(pair.rows("ladder_decisions", where="mode = 'refused'")) == 1  # no fill: still a refusal


def test_the_shares_filled_so_far_are_the_pairs_own_and_check_reads(pair):
    part_fill(pair)
    ticks = [json.loads(x) for x in (pair.ledger().parent / "ticks.jsonl").read_text().splitlines()]
    assert ticks[-1]["positions_differ"] == []
    assert pair.rows("ladder_decisions", where="mode = 'positions'") == []
    _, said = pair.ask("--check")
    assert said["ok"] is True and said["seen_so_far"]["part_fills"] == 1


# --------------------------------------------------------------------------- never sold short
@pytest.mark.parametrize("why", ["fewer", "unreadable", "other-stage"])
def test_no_sell_goes_out_that_could_open_a_short(pair, why):
    pair.open_lot()
    if why == "other-stage":  # `on` holds three as well, and Alpaca only four of the six
        pair.tick("09:02", stage="on", start_date=DAY)
        pair.api.trade(BUY1, 93.0)
        pair.api.shares("TQQQ", -2)
    else:
        pair.api.of(f"{SELL1}.t")["status"] = "expired"
        if why == "fewer":
            pair.api.shares("TQQQ", -1)
        else:
            answer = pair.api._answer
            pair.patch.setattr(
                pair.api, "_answer",
                lambda m, p, q, s: (500, {"message": "no"}) if p == "/v2/positions" else answer(m, p, q, s),
            )  # fmt: skip
    sells = pair.api.ids("sell")
    pair.tick("09:03")
    assert pair.api.ids("sell") == sells
    stage = "on" if why == "other-stage" else "trial"
    held = pair.rows("ladder_decisions", stage, "mode = 'alert' AND reason LIKE 'sell_held_back%'")
    assert held
    if why == "fewer":
        pair.api.shares("TQQQ", 1)
        pair.tick("09:04")
        assert len(pair.api.ids("sell")) == len(sells) + 1


def test_a_price_alpaca_changed_is_alerted_and_nothing_is_sent(pair):
    pair.open_lot()
    pair.api.of(f"{SELL1}.t")["limit_price"] = "96.50"
    sent = len(pair.sent)
    pair.tick("09:02")
    [row] = pair.rows("ladder_decisions", where="reason = 'limit_changed_by_broker'")
    assert json.loads(row["detail"])["limit"] == "96.50" and len(pair.sent) == sent


# --------------------------------------------------------------------------- money
def _day_total(rates=None):
    fills = [
        {"symbol": "TQQQ", "action": side, "quantity": 3, "fill_price": price}
        for side, price in (("buy", 93.0), ("sell", 96.72), ("buy", 86.49))
    ]
    return alpaca_fees.day_fees(fills, rates=alpaca_fees.schedule(rates))["total"]


@pytest.mark.parametrize("rates", [None, {"sec_rate_on_sales": 0.01}])
def test_a_day_s_fees_are_alpaca_s_published_ones(pair, rates):
    if rates:
        path = _home.home() / "config.json"
        doc = json.loads(path.read_text())
        doc["broker"]["alpaca_fees"] = rates
        path.write_text(json.dumps(doc))
    pair.open_lot()
    pair.tick("09:02", max_open_lots=2)
    pair.at("09:03")
    pair.api.trade(f"{SELL1}.t", 96.72)
    pair.tick()
    pair.at("09:04")
    pair.api.trade(f"{BUY2}.t", 86.49)
    pair.tick()
    rows = pair.rows("ladder_orders", where="filled_shares > 0")
    assert len(rows) == 3 and {r["fees_source"] for r in rows} == {"modeled_alpaca"}
    assert round(sum(r["fees"] for r in rows), 2) == _day_total(rates) > 0
    closed, held = pair.rows()
    assert closed["status"] == "closed" and held["status"] == "open"
    assert closed["fees_source"] == held["fees_source"] == "modeled_alpaca"
    assert closed["gross_pnl"] == round(closed["entry_value"] + closed["exit_value"], 2) == 11.16
    assert closed["fees"] == round(closed["buy_fees"] + closed["sell_fees"], 2)
    assert closed["net_pnl"] == round(closed["gross_pnl"] - closed["fees"], 2)


def test_a_bad_fee_rate_stops_buys_and_leaves_the_net_unknown(pair):
    pair.open_lot()
    path = _home.home() / "config.json"
    good = path.read_text()
    doc = json.loads(good)
    doc["broker"]["alpaca_fees"] = {"sec": 1}
    path.write_text(json.dumps(doc))
    pair.api.trade(f"{SELL1}.t", 96.72)
    pair.tick("09:02", max_open_lots=2)
    [lot] = pair.rows()
    assert (lot["status"], lot["gross_pnl"]) == ("closed", 11.16)
    assert lot["fees"] is None and lot["net_pnl"] is None and len(pair.api.ids("buy")) == 1
    gates = {g["name"]: g for g in pair.ask("--status")[1]["gates"]}
    assert gates["pair.fees"]["ok"] is False and "sec" in gates["pair.fees"]["reason"]
    path.write_text(good)
    pair.tick("09:03")
    [lot] = pair.rows()
    assert lot["net_pnl"] == round(lot["gross_pnl"] - lot["fees"], 2) and lot["fees"] > 0


# --------------------------------------------------------------------------- the shared account
def test_meic_s_options_and_orders_are_not_the_ladder_s(pair):
    pair.api.hold_position("SPXW  261123C06000000", -1)
    pair.api.orders["m1"] = {
        "id": "m1", "client_order_id": "meic-entry-1", "status": "new", "symbol": "", "order_class": "mleg",
        "side": "", "qty": "1", "filled_qty": "0", "limit_price": "-2.00", "filled_avg_price": None,
        "legs": [{"symbol": "SPXW261123C06000000", "qty": "1", "filled_qty": "0", "side": "sell"}],
    }  # fmt: skip
    pair.open_lot()
    out = pair.tick("20:00")
    assert out["orphans"] == 0 and out["positions"]["blocked"] == {}
    assert pair.api.orders["m1"]["status"] == "new"
    published = _home.state_dir() / "live_known_orders"
    assert [p.name for p in published.glob("*.json")] == ["ladder.alpaca.paper.json"]


def test_every_stage_s_orders_are_published_together(pair):
    pair.open_lot()
    pair.tick("09:02", stage="on", start_date=DAY)
    pair.tick("09:03")
    doc = json.loads((_home.state_dir() / "live_known_orders" / "ladder.alpaca.paper.json").read_text())
    assert sorted(doc["order_ids"]) == sorted(pair.api.submitted)


# --------------------------------------------------------------------------- --status and --check
def test_status_names_the_account_and_its_stage(pair):
    pair.open_lot()
    code, said = pair.ask("--status")
    assert code == 0 and said["account_name"] == PAIR and said["stage"] == "trial"
    assert said["arm_exempt"] is True and said["mode"] == "paper" and said["start_date"] is None
    assert not {"armed_today", "standing", "arm_persists"} & set(said)
    assert (said["open_lots"], said["working_orders"]) == (1, 1)
    assert AlpacaHarness.ACCOUNT not in json.dumps(said)
    pair.entry.update(stage="on", start_date=DAY)
    assert pair.ask("--status")[1]["other_stages_held"] == ["trial"]


def _names(said):
    return [f["fail"] for f in said["fails"]]


def _session(pair, act=None):
    """A whole session of ticks, short so that the test is, with `act(minute)` before each."""
    pair.entry.update(session_start="09:00", disarm_at="10:00")
    for minute in range(9 * 60, 10 * 60 + 1, paper_pair.TICK_GAP_MINUTES):
        if act:
            act(minute)
        pair.tick(f"{minute // 60:02d}:{minute % 60:02d}")
    pair.at("10:05")


def test_check_with_no_session(pair):
    assert _names(pair.ask("--check")[1]) == ["no_session"]


@pytest.mark.parametrize("stage", ["dry_run", "trial", "on"])
def test_check_passes_a_good_session(pair, stage):
    pair.entry.update(stage=stage, start_date=DAY)
    tag = ".t" if stage == "trial" else ""

    def act(minute):
        if minute == 9 * 60 + 20 and stage != "dry_run":
            pair.at("09:20")
            pair.api.trade(BUY1 + tag, 93.0)

    _session(pair, act)
    _, said = pair.ask("--check")
    assert said["fails"] == [] and said["pass"] is True and said["session"] == DAY
    assert said["seen_so_far"]["buy_fills"] == (0 if stage == "dry_run" else 1)
    assert said["seen_so_far"]["outside_regular_hours"] == (0 if stage == "dry_run" else 1)
    assert said["seen_so_far"]["part_fills"] == 0


def test_check_names_what_went_wrong(pair):
    pair.open_lot()
    pair.tick("09:02", max_open_lots=2)
    _, said = pair.ask("--check")
    assert {"window_not_over", "window_not_covered"} <= set(_names(said))
    pair.api.submit_answer = (403, {"message": "insufficient buying power"})
    pair.api.of(f"{SELL1}.t")["status"] = "expired"
    pair.api.shares("TQQQ", 1)
    pair.tick("09:03")
    _, said = pair.ask("--check")
    assert {"rejected", "no_sell_resting", "positions_differ"} <= set(_names(said))
    pair.at("20:10")  # nothing ran at 20:00, so the second buy still rests
    assert "buy_left_resting" in _names(pair.ask("--check")[1])


def test_check_names_an_order_no_ledger_knows(pair):
    pair.tick()
    stray = {**next(iter(pair.api.orders.values())), "id": "stray", "client_order_id": BUY1}
    pair.api.orders["stray"] = stray  # no stage mark: `on`'s, and `on` has no ledger
    pair.tick("09:01")
    assert "unknown_order" in _names(pair.ask("--check")[1])
    assert "stray" not in {r["order_id"] for r in pair.rows("ladder_orders")}


def test_check_names_a_dry_run_order_that_was_not_built(pair, monkeypatch):
    monkeypatch.setattr(live_tick, "dry_run_place", lambda b, s: {"ok": False, "error": "bad order"})
    pair.tick("09:00", stage="dry_run")
    assert "not_built" in _names(pair.ask("--check")[1])


def test_check_is_a_pair_s_alone(pair):
    code, said = pair.ask("--check", login=None)
    assert code == 1 and "--login" in said["error"]


def test_a_pair_takes_the_halt_rule_from_live_unless_it_has_its_own():
    from cherrypick.ladder import live_account as la

    base = {"live": {"on_halt": {"resting_entries": "keep"}}, "live_accounts": {"alpaca.paper": {}}}
    assert la.config_view(base, "alpaca.paper")["live"]["on_halt"] == {"resting_entries": "keep"}
    base["live_accounts"]["alpaca.paper"]["on_halt"] = {"resting_entries": "cancel"}
    assert la.config_view(base, "alpaca.paper")["live"]["on_halt"] == {"resting_entries": "cancel"}


def test_a_halt_setting_that_does_not_read_stops_the_pairs_buys_and_cancels_none(pair):
    pair.tick("09:00", max_open_lots=1)
    assert pair.api.resting("buy") == [f"{BUY1}.t"]
    pair.tick("09:01", max_open_lots=2, on_halt={"resting_entries": "kep"})
    assert pair.api.resting("buy") == [f"{BUY1}.t"] and pair.api.ids("buy") == [f"{BUY1}.t"]

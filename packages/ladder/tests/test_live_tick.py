"""The live tick against a fake broker: reconcile before plan, the ledger, dry-run, the gates, disarm,
orphans, the persisted hold and several funds. No real broker is ever called."""

import json
import pathlib
from datetime import datetime

import pytest
from cherrypick.core import broker as core_broker
from cherrypick.core import fees as core_fees
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from cherrypick.core.clock import ET

from cherrypick.ladder import live_db, live_loop, live_tick, orders

DAY = "2026-11-23"  # a Monday, a trading day
ACCOUNT = "12345670000"
EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "config.example.json"
FILLED_AT = "2026-11-23T10:30:00-05:00"


def at(hhmm: str, day: str = DAY) -> datetime:
    h, m = hhmm.split(":")
    return datetime.fromisoformat(day).replace(hour=int(h), minute=int(m), tzinfo=ET)


def live_config(**live) -> dict:
    cfg = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    cfg["live"].update({"enabled": True, "gate0_confirmed": "owner 2026-11-20", "dry_run": False})
    cfg["live"].update(live)
    return cfg


def two_fund_config(**live) -> dict:
    cfg = live_config(
        **{"symbols": ["TQQQ", "SOXL"], "max_open_lots_total": 2, "correlated_groups": {}, **live}
    )
    cfg["names"]["SOXL"] = {}
    return cfg


# --------------------------------------------------------------------------- the fake broker
class FakeBroker:
    """The `core.execution.Broker` interface the tick uses, over an in-memory book."""

    def __init__(self):
        self.book: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.next_id = 1000
        self.working_error: Exception | None = None
        self.orders_error: Exception | None = None
        self.unreadable: set[str] = set()
        self.transactions: list[dict] = []
        self.shares: dict[str, float] = {}  # equity shares held, moved by every fill
        self.extra: list[dict] = []  # positions the ladder did not make (options, hand-held shares)
        self.positions_error = False
        self.positions_calls = 0
        self.refuse_validation: str | None = None  # the broker's dry run refuses with this reason
        self.validation_error: Exception | None = None  # the broker's dry run cannot be reached
        self.refuse_sell_validation: str | None = None  # ... refuses a sell only, with this reason
        self.sell_validation_error: Exception | None = None  # ... cannot be reached for a sell only
        # The account's cash read (`cash_funds`): margin unless a test makes it a cash account.
        self.funds: dict | None = {"margin_or_cash": "Margin", "cash_balance": 50_000.0,
                                   "cash_available_to_withdraw": 50_000.0, "equity_buying_power": 50_000.0,
                                   "pending_cash": 0.0}  # fmt: skip

    # --- what the tick calls
    def cash_funds(self):
        return None if self.funds is None else dict(self.funds)

    def positions(self):
        self.positions_calls += 1
        if self.positions_error:
            return None
        rows = [
            {"symbol": s, "instrument_type": "Equity", "underlying_symbol": s, "quantity": q}
            for s, q in self.shares.items()
            if q
        ]
        return rows + [dict(r) for r in self.extra]

    def place(self, spec, live):
        eid = spec["external_identifier"]
        self.calls.append(("place", eid, live))
        if not live:
            # The broker's dry run: it checks the order and states its effect, and books nothing.
            sell = spec["legs"][0]["action"] == "sell to close"
            if sell and self.sell_validation_error is not None:
                raise self.sell_validation_error
            if sell and self.refuse_sell_validation:
                return {
                    "ok": False,
                    "error": "pre-flight validation failed",
                    "problems": [self.refuse_sell_validation],
                }
            if self.refuse_validation:
                return {
                    "ok": False,
                    "error": "pre-flight validation failed",
                    "problems": [self.refuse_validation],
                }
            if self.validation_error is not None:
                raise self.validation_error
            return {
                "ok": True,
                "dry_run": True,
                "buying_power": {"change": -round(spec["price"] * spec["legs"][0]["quantity"], 2)},
                "response": {"fee_calculation": {"total_fees": "0.01"}, "warnings": []},
            }
        oid = str(self.next_id)
        self.next_id += 1
        leg = spec["legs"][0]
        self.book[oid] = {
            "order_id": oid,
            "external_identifier": eid,
            "status": "Live",
            "underlying_symbol": leg["symbol"],
            "price": spec["price"],
            "fills": [],
            "terminal": False,
        }
        return {"ok": True, "order_id": oid, "external_identifier": eid}

    def cancel(self, order_id):
        self.calls.append(("cancel", self.book[order_id]["external_identifier"]))
        row = self.book[order_id]
        row.update(status="Cancelled", terminal=True)
        return {"ok": True, "order_id": order_id}

    def status(self, order_id):
        if order_id in self.unreadable:
            return {"order_id": order_id, "status": None, "error": "boom"}
        row = self.book[order_id]
        return {
            "order_id": order_id,
            "status": row["status"],
            "price": str(row["price"]),
            "external_identifier": row["external_identifier"],
            "fills": list(row["fills"]),
        }

    def working_orders(self):
        if self.working_error:
            raise self.working_error
        return [self._row(r) for r in self.book.values() if not r["terminal"]]

    def orders_today(self):
        if self.orders_error:
            raise self.orders_error
        return [self._row(r) for r in self.book.values()]

    def history(self, trade_date, symbol=None):
        return list(self.transactions), None

    @staticmethod
    def _row(r):
        return {k: r[k] for k in ("order_id", "external_identifier", "status", "underlying_symbol")}

    # --- what a test does to the world
    def fill(self, order_id, price, qty=None, at=FILLED_AT):
        row = self.book[order_id]
        spec_qty = qty if qty is not None else int(orders.parse_id(row["external_identifier"])["shares"])
        row["fills"] = [{"quantity": str(spec_qty), "fill_price": str(price), "filled_at": at, "symbol": "x"}]
        row.update(status="Filled", terminal=True)
        parsed = orders.parse_id(row["external_identifier"]) or {}
        symbol = row["underlying_symbol"]
        sign = 1 if parsed.get("side") == "buy" else -1
        self.shares[symbol] = self.shares.get(symbol, 0) + sign * spec_qty

    def part_fill(self, order_id, price, qty):
        """Some shares fill and the order goes on working."""
        self.fill(order_id, price, qty)
        self.book[order_id].update(status="Live", terminal=False)

    def hand_order(self, eid, symbol="TQQQ"):
        oid = str(self.next_id)
        self.next_id += 1
        self.book[oid] = {
            "order_id": oid, "external_identifier": eid, "status": "Live", "underlying_symbol": symbol,
            "price": 1.0, "fills": [], "terminal": False,
        }  # fmt: skip
        return oid

    def order_id_of(self, client_prefix):
        return next(
            o for o, r in self.book.items() if (r["external_identifier"] or "").startswith(client_prefix)
        )

    def placed(self, side=None):
        out = [c[1] for c in self.calls if c[0] == "place"]
        return [e for e in out if side is None or orders.parse_id(e)["side"] == side]

    def cancelled(self):
        return [c[1] for c in self.calls if c[0] == "cancel"]


# --------------------------------------------------------------------------- the world
@pytest.fixture(autouse=True)
def seams(monkeypatch):
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: True)
    monkeypatch.setattr(live_loop, "_designated", lambda: ACCOUNT)


@pytest.fixture
def world(managed_home, cache, tmp_path):
    managed_home.mkdir(parents=True, exist_ok=True)
    (managed_home / "config.json").write_text(
        json.dumps({"modules": {"ladder": {"enabled": True}}}), encoding="utf-8"
    )
    cache.summary("TQQQ", DAY, prev_day_close=100.0)
    cache.quote("TQQQ", 95.0, 95.1)
    conn = live_db.connect(str(tmp_path / "live_trades.db"))
    arm(DAY)

    class World:
        pass

    w = World()
    w.cache, w.conn, w.broker = cache, conn, FakeBroker()
    return w


COVERED = ["SOXL", "TQQQ"]  # the symbols the test's YES was given for


def arm(day: str = DAY) -> None:
    _live.write_arm_record("ladder", date=day, at="t", armed_by="test", stamp={"symbols": COVERED})


def disarm() -> None:
    _live.disarm("ladder")


def tick(w, cfg, hhmm, *, broker=None, day=DAY):
    return live_tick.run_once(
        cfg,
        broker=broker if broker is not None else w.broker,
        conn=w.conn,
        cache_path=w.cache.path,
        when=at(hhmm, day),
        designated=ACCOUNT,
    )


def lots(w, status=None):
    sql = "SELECT * FROM ladder_positions" + (" WHERE status = ?" if status else "")
    return [dict(r) for r in w.conn.execute(sql, (status,) if status else ())]


def decisions(w, mode):
    return [dict(r) for r in w.conn.execute("SELECT * FROM ladder_decisions WHERE mode = ?", (mode,))]


BUY1 = "ldr.b.TQQQ.20261123.1.10x9300"
SELLCHK = orders.sell_id("session:TQQQ:2026-11-23:1", 10, 96.72)  # the sell BUY1 would lead to


# --------------------------------------------------------------------------- reconcile before plan
def test_a_buy_that_filled_unseen_becomes_a_lot_and_its_sell_rests_with_no_cancel(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    assert world.broker.placed() == [BUY1]
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)  # filled; the ledger has not seen it
    out = tick(world, cfg, "09:01")
    assert world.broker.cancelled() == []
    assert world.broker.placed("buy") == [BUY1]  # not placed a second time
    [lot] = lots(world)
    assert (lot["symbol"], lot["quantity"], lot["buy_price"], lot["status"]) == ("TQQQ", 10, 93.0, "open")
    assert lot["position_id"] == "session:TQQQ:2026-11-23:1"
    assert world.broker.placed("sell") == [orders.sell_id(lot["position_id"], 10, 96.72)]
    assert out["new_lots"] == [lot["position_id"]]


def test_a_filled_buy_is_one_lot_however_many_ticks_read_it(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    for hhmm in ("09:01", "09:02", "09:03"):
        tick(world, cfg, hhmm)
    assert len(lots(world)) == 1
    assert len(world.broker.placed("sell")) == 1


def test_the_new_lot_carries_the_brokers_fill_and_ids(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    oid = world.broker.order_id_of("ldr.b")
    world.broker.fill(oid, 92.5)  # better than the limit: the fill is what is recorded
    tick(world, cfg, "09:01")
    [lot] = lots(world)
    assert lot["buy_price"] == 92.5 and lot["buy_level"] == 93.0 and lot["entry_value"] == -925.0
    assert lot["buy_order_id"] == oid and lot["buy_client_id"] == BUY1
    assert lot["buy_fees"] == core_fees.stock_trade_fee(10, 92.5, side="buy", ndigits=4)
    assert lot["target_price"] == 96.2  # worked from the fill: ceil(92.5 * 1.04)
    row = live_db.order(world.conn, BUY1)
    assert row["final"] == 1 and row["state"] == "filled" and row["fill_source"] == "fills"


def test_a_sell_fill_closes_the_lot_with_realized_money_that_adds_up(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    world.broker.fill(world.broker.order_id_of("ldr.s"), 96.72, at="2026-11-23T11:30:00-05:00")
    out = tick(world, cfg, "09:02")
    [lot] = lots(world)
    assert out["closed_lots"] == [lot["position_id"]] and lot["status"] == "closed"
    buy_fee = core_fees.stock_trade_fee(10, 93.0, side="buy", ndigits=4)
    sell_fee = core_fees.stock_trade_fee(10, 96.72, side="sell", ndigits=4)
    assert lot["entry_value"] == -930.0 and lot["exit_value"] == 967.2
    assert lot["gross_pnl"] == round(lot["entry_value"] + lot["exit_value"], 2) == 37.2
    assert lot["fees"] == round(buy_fee + sell_fee, 2) and lot["settlement"] == 0.0 and lot["slippage"] == 0.0
    assert lot["net_pnl"] == round(lot["gross_pnl"] - lot["fees"], 2)
    assert (lot["buy_fees"], lot["sell_fees"]) == (buy_fee, sell_fee)
    assert lot["exit_reason"] == "target_gain" and lot["hold_days"] == 0
    assert lot["sell_client_id"].startswith("ldr.s.") and lot["fees_source"] == "modeled"


def test_the_brokers_own_fee_rows_replace_the_modeled_fee(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    buy = world.broker.order_id_of("ldr.b")
    world.broker.fill(buy, 93.0)
    tick(world, cfg, "09:01")
    sell = world.broker.order_id_of("ldr.s")
    world.broker.fill(sell, 96.72)
    world.broker.transactions = [
        {"transaction_type": "Trade", "order_id": int(buy), "clearing_fees": "0.10", "regulatory_fees": "0"},
        {
            "transaction_type": "Trade",
            "order_id": int(sell),
            "clearing_fees": "0.10",
            "regulatory_fees": "0.32",
        },
        {"transaction_type": "Trade", "order_id": 5, "clearing_fees": "9.99"},
    ]
    tick(world, cfg, "09:02")
    [lot] = lots(world)
    assert (lot["buy_fees"], lot["sell_fees"], lot["fees"]) == (0.1, 0.42, 0.52)
    assert lot["net_pnl"] == round(37.2 - 0.52, 2) and lot["fees_source"] == "broker"


def test_a_partly_sold_lot_stays_open_alerts_and_gets_no_second_sell(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    sell = world.broker.order_id_of("ldr.s")
    world.broker.fill(sell, 96.72, qty=4)
    world.broker.book[sell]["status"] = "Cancelled"  # ended with 4 of 10 sold
    world.broker.calls.clear()
    out = tick(world, cfg, "09:02")
    assert lots(world)[0]["status"] == "open" and out["reconcile"]["alerts"][0]["kind"] == "partial_sell"
    assert any(d["reason"] == "partial_sell" for d in decisions(world, "alert"))
    tick(world, cfg, "09:03")
    assert world.broker.placed("sell") == []  # never a second sell for shares that are partly gone
    assert any(d["reason"].startswith("partial_sell_review") for d in decisions(world, "alert"))


def test_an_order_the_broker_ended_unfilled_is_not_re_placed_the_same_session(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.cancel(world.broker.order_id_of("ldr.b"))  # ended by hand at the broker
    world.broker.calls.clear()
    tick(world, cfg, "09:01")
    assert world.broker.calls == []
    assert live_db.order(world.conn, BUY1)["ended_session"] == DAY


def test_a_buy_the_ladder_cancelled_itself_is_placed_again_when_it_is_wanted_again(world):
    # The ladder's own cancel (here the halt flag, then cleared) is not the broker ending the order.
    cfg = live_config()
    tick(world, cfg, "09:00")
    assert world.broker.placed("buy") == [BUY1]
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    for hhmm in ("09:01", "09:02"):
        tick(world, cfg, hhmm)
    assert BUY1 in world.broker.cancelled()
    flag.unlink()
    for hhmm in ("09:03", "09:04"):
        tick(world, cfg, hhmm)
    assert world.broker.placed("buy").count(BUY1) == 2
    assert not any(d["reason"] == "ended_today" for d in decisions(world, "blocked"))


def test_a_buy_placed_again_that_the_broker_then_ends_is_not_placed_a_third_time(world):
    """The ladder's earlier cancel of the same id must not pass for the broker ending the second order."""
    cfg = live_config()
    tick(world, cfg, "09:00")
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    tick(world, cfg, "09:01")
    flag.unlink()
    tick(world, cfg, "09:02")
    tick(world, cfg, "09:03")
    assert world.broker.placed("buy").count(BUY1) == 2
    [last] = [w for w in world.broker.working_orders() if w["external_identifier"] == BUY1]
    world.broker.book[last["order_id"]].update(status="Cancelled", terminal=True)  # by hand at the broker
    tick(world, cfg, "09:04")
    tick(world, cfg, "09:05")
    assert world.broker.placed("buy").count(BUY1) == 2


def test_an_unreadable_order_status_stops_the_plan(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.unreadable = {world.broker.order_id_of("ldr.b")}
    world.broker.calls.clear()
    out = tick(world, cfg, "09:01")
    assert out["skipped"] == "reconcile_incomplete" and world.broker.calls == []


def test_an_unreadable_order_list_stops_the_plan(world):
    cfg = live_config()
    world.broker.orders_error = RuntimeError("down")
    out = tick(world, cfg, "09:00")
    assert out["skipped"] == "reconcile_incomplete" and world.broker.calls == []


# --------------------------------------------------------------------------- unarmed and outside the window
def test_unarmed_reconciles_a_fill_and_sends_nothing(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    disarm()
    world.broker.calls.clear()
    out = tick(world, cfg, "09:01")
    assert world.broker.calls == []
    assert len(lots(world)) == 1 and out["new_lots"]  # read and recorded
    assert out["planned"] is False


def test_unarmed_cancels_nothing_even_with_a_resting_buy(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    disarm()
    world.broker.calls.clear()
    tick(world, cfg, "21:00")
    tick(world, cfg, "09:30")
    assert world.broker.calls == []


def test_before_session_start_only_reconciles(world):
    cfg = live_config()
    out = tick(world, cfg, "07:30")
    assert world.broker.calls == [] and out["planned"] is False


def test_a_stale_arm_record_is_removed_before_any_broker_read(world):
    arm("2026-11-20")
    out = tick(world, live_config(), "09:00")
    assert not live_loop.arm_stamp_date()
    assert world.broker.calls == [] and out["planned"] is False


def test_gates_unmet_means_the_broker_is_not_even_built(world, no_broker_built):
    cfg = live_config(enabled=False)
    out = live_tick.run_once(
        cfg, conn=world.conn, cache_path=world.cache.path, when=at("09:00"), designated=ACCOUNT
    )
    assert no_broker_built == []
    assert out["skipped"] == "gates_unmet"


def test_past_disarm_at_the_loop_disarms_even_with_a_gate_unmet(world, monkeypatch):
    """A gate switched off while armed (live.enabled false mid-session) must not leave the arm record
    valid past disarm_at: the watchdog would read it as a failed self-disarm and halt the suite."""
    built = []
    monkeypatch.setattr(live_tick, "BrokerAdapter", lambda config: built.append(1))
    cfg = live_config(enabled=False)
    out = tick(world, cfg, "19:30", broker=None)
    assert out["skipped"] == "gates_unmet" and live_loop.arm_stamp_date() == DAY
    assert "disarmed" not in out
    out = tick(world, cfg, "20:00", broker=None)
    assert out["skipped"] == "gates_unmet" and out["disarmed"] is True
    assert live_loop.arm_stamp_date() is None and built == []


# --------------------------------------------------------------------------- dry-run
def test_dry_run_sends_nothing_and_journals_the_intended_orders(world):
    cfg = live_config(dry_run=True)
    out = tick(world, cfg, "09:00")
    # the one broker call is its own dry run of the intent: nothing goes out live, nothing is booked
    # ... and its dry run of the sell that intent would lead to
    assert world.broker.calls == [("place", BUY1, False), ("place", SELLCHK, False)]
    assert world.broker.book == {}
    assert out["dry_run"] is True and out["placed"] == 1
    [row] = decisions(world, "dry_run")
    assert BUY1 in row["reason"] and row["accepted"] == 1
    detail = json.loads(row["detail"])
    assert detail["shares"] == 10 and detail["limit"] == 93.0 and detail["tif"] == "Ext"
    assert live_db.orders(world.conn) == []  # nothing placed, so no order row
    tick(world, cfg, "09:01")
    [row] = decisions(world, "dry_run")  # the same intent is not journaled again ...
    assert row["occurrences"] == 1
    assert [i["what"] for i in live_tick.read_checks()["intents"]] == [
        f"place buy TQQQ {BUY1}"
    ]  # ... and is listed
    assert len(world.broker.calls) == 2  # ... and neither it nor its sell is validated again


# --------------------------------------------------------------------------- validate-only (#1496)
def test_a_dry_run_intent_carries_the_brokers_validation(world):
    tick(world, live_config(dry_run=True), "09:00")
    [row] = decisions(world, "dry_run")
    v = json.loads(row["detail"])["validation"]
    assert v["ok"] is True and v["fees"] == {"total_fees": "0.01"} and v["buying_power"] == {"change": -930.0}
    assert "account" not in json.dumps(v)  # the verdict, never the account it was asked on
    assert live_tick.read_checks()["intents"][0]["validation"]["ok"] is True


def test_a_refused_intent_journals_the_brokers_reasons_and_is_not_asked_again(world):
    world.broker.refuse_validation = "Extended hours orders are not allowed for this account"
    cfg = live_config(dry_run=True)
    tick(world, cfg, "09:00")
    tick(world, cfg, "09:01")
    [row] = decisions(world, "dry_run")
    v = json.loads(row["detail"])["validation"]
    assert v["ok"] is False and v["problems"] == ["Extended hours orders are not allowed for this account"]
    assert world.broker.calls == [("place", BUY1, False), ("place", SELLCHK, False)]  # asked once each


def test_an_unreachable_broker_is_asked_again_and_its_answer_lands_on_the_same_row(world):
    world.broker.validation_error = TimeoutError("broker down")
    cfg = live_config(dry_run=True)
    tick(world, cfg, "09:00")
    [row] = decisions(world, "dry_run")
    assert json.loads(row["detail"])["validation"] == {"ok": False, "error": "TimeoutError: broker down"}
    world.broker.validation_error = None
    tick(world, cfg, "09:01")
    [row] = decisions(world, "dry_run")  # still one row, now with the broker's answer
    assert json.loads(row["detail"])["validation"]["ok"] is True
    # the broker was down for the buy, so its sell waited; both are asked now
    assert world.broker.calls == [("place", BUY1, False), ("place", BUY1, False), ("place", SELLCHK, False)]
    tick(world, cfg, "09:02")
    assert len(world.broker.calls) == 3  # answered: not asked again


def test_a_broker_that_gives_no_answer_is_asked_once_a_tick_not_once_an_intent(world):
    """Each call can take its full deadline; one dead broker must not cost every intent that, in turn."""
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 48.0, 48.1)
    world.broker.validation_error = TimeoutError("broker down")
    cfg = two_fund_config(dry_run=True)
    tick(world, cfg, "09:00")
    assert (
        len(world.broker.calls) == 1
    )  # the first intent's sell and the second fund's wait for the next tick
    rows = decisions(world, "dry_run")
    assert len(rows) == 2 and all(json.loads(r["detail"])["validation"]["ok"] is False for r in rows)
    world.broker.validation_error = None
    tick(world, cfg, "09:01")
    assert len(world.broker.calls) == 5  # both intents and both sells asked once the broker answers
    assert all(json.loads(r["detail"])["validation"]["ok"] is True for r in decisions(world, "dry_run"))


def test_a_dry_run_buy_intent_gets_a_validated_hypothetical_sell(world):
    tick(world, live_config(dry_run=True), "09:00")
    [row] = decisions(world, "sell_check")
    assert row["reason"] == f"sell check TQQQ {SELLCHK}" and row["accepted"] == 1
    d = json.loads(row["detail"])
    assert d["hypothetical"] is True and d["buy"] == BUY1 and d["lot"] == "session:TQQQ:2026-11-23:1"
    assert d["shares"] == 10 and d["limit"] == 96.72 and d["tif"] == "GTC Ext"
    assert d["validation"]["ok"] is True and d["validation"]["fees"] == {"total_fees": "0.01"}
    assert "account" not in json.dumps(d["validation"])
    # the sell check is not an intent: `--status` lists the buy alone
    assert [i["what"] for i in live_tick.read_checks()["intents"]] == [f"place buy TQQQ {BUY1}"]


def test_the_sell_check_places_nothing_and_writes_no_lot_or_order(world):
    cfg = live_config(dry_run=True)
    out = tick(world, cfg, "09:00")
    tick(world, cfg, "09:01")
    assert world.broker.book == {} and all(call[2] is False for call in world.broker.calls)
    assert lots(world) == [] and live_db.orders(world.conn) == []
    assert live_loop.book_counts() == (0, 0)
    assert out["placed"] == 1  # the buy intent alone
    assert [a["side"] for a in out["plan"]["actions"]] == ["buy"]  # and no sell is planned from it


def test_a_refused_sell_check_is_asked_once_and_the_buys_answer_is_its_own(world):
    world.broker.refuse_sell_validation = "GTC extended orders are not allowed"
    cfg = live_config(dry_run=True)
    tick(world, cfg, "09:00")
    tick(world, cfg, "09:01")
    [buy] = decisions(world, "dry_run")
    assert json.loads(buy["detail"])["validation"]["ok"] is True
    [row] = decisions(world, "sell_check")
    v = json.loads(row["detail"])["validation"]
    assert v["ok"] is False and v["problems"] == ["GTC extended orders are not allowed"]
    assert world.broker.calls == [("place", BUY1, False), ("place", SELLCHK, False)]


def test_a_sell_check_the_broker_could_not_answer_is_asked_again_on_the_same_row(world):
    world.broker.sell_validation_error = TimeoutError("broker down")
    cfg = live_config(dry_run=True)
    tick(world, cfg, "09:00")
    [row] = decisions(world, "sell_check")
    assert json.loads(row["detail"])["validation"] == {"ok": False, "error": "TimeoutError: broker down"}
    world.broker.sell_validation_error = None
    tick(world, cfg, "09:01")
    [row] = decisions(world, "sell_check")
    assert json.loads(row["detail"])["validation"]["ok"] is True
    assert world.broker.calls == [
        ("place", BUY1, False),
        ("place", SELLCHK, False),
        ("place", SELLCHK, False),
    ]


def test_an_account_number_in_the_brokers_text_is_masked_on_a_sell_check_too(world):
    world.broker.refuse_sell_validation = "not permitted for account_number=5WX12345"
    tick(world, live_config(dry_run=True), "09:00")
    [row] = decisions(world, "sell_check")
    assert "5WX12345" not in row["detail"] and "2345" in row["detail"]


def test_an_account_number_in_the_brokers_text_is_masked_in_the_journal_and_the_checks(world):
    world.broker.refuse_validation = "not permitted for account_number=5WX12345"
    tick(world, live_config(dry_run=True), "09:00")
    [row] = decisions(world, "dry_run")
    assert "5WX12345" not in row["detail"] and "2345" in row["detail"]
    assert "5WX12345" not in json.dumps(live_tick.read_checks()["intents"])


def test_validation_can_be_switched_off(world):
    tick(world, live_config(dry_run=True, validate_dry_run=False), "09:00")
    [row] = decisions(world, "dry_run")
    assert world.broker.calls == [] and "validation" not in json.loads(row["detail"])
    assert decisions(world, "sell_check") == []  # no validation, so no sell check either


@pytest.mark.parametrize("value", [True, None, "false", 0])
def test_validation_is_on_unless_exactly_false(value):
    assert live_tick.validate_dry_run({"live": {"validate_dry_run": value}}) is True
    assert live_tick.validate_dry_run({"live": {}}) is True
    assert live_tick.validate_dry_run({"live": {"validate_dry_run": False}}) is False


def test_live_mode_does_not_validate_separately(world):
    tick(world, live_config(dry_run=False), "09:00")
    assert world.broker.calls == [("place", BUY1, True)]  # the live path's own preflight is core's
    assert decisions(world, "sell_check") == []  # and a live buy builds no hypothetical sell


@pytest.mark.parametrize("value", [True, "false", None, 0, "no"])
def test_only_a_literal_false_leaves_dry_run(value):
    assert live_tick.dry_run({"live": {"dry_run": value}}) is True
    assert live_tick.dry_run({"live": {}}) is True
    assert live_tick.dry_run({"live": {"dry_run": False}}) is False


def test_the_shipped_example_is_dry():
    assert json.loads(EXAMPLE.read_text(encoding="utf-8"))["live"]["dry_run"] is True


def test_live_submission_goes_out_marked_live_when_dry_run_is_off(world):
    tick(world, live_config(dry_run=False), "09:00")
    assert world.broker.calls == [("place", BUY1, True)]
    row = live_db.order(world.conn, BUY1)
    assert row["state"] == "working" and row["order_id"] and row["account"] == "****0000"
    assert decisions(world, "order") and not decisions(world, "dry_run")


def test_a_halted_day_cancels_the_resting_buy_and_still_places_a_sell(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    world.broker.calls.clear()
    tick(world, cfg, "09:01")
    assert world.broker.placed("buy") == [] and len(world.broker.placed("sell")) == 1


# --------------------------------------------------------------------------- settled cash
def cash_account(w, withdraw, bp=50_000.0):
    w.broker.funds = {"margin_or_cash": "Cash", "cash_balance": 50_000.0,
                      "cash_available_to_withdraw": withdraw, "equity_buying_power": bp,
                      "pending_cash": 0.0}  # fmt: skip


def test_a_cash_account_places_a_buy_its_settled_cash_covers(world):
    cash_account(world, 930.0)  # the lot is 10 x 93.00
    out = tick(world, live_config(), "09:00")
    assert world.broker.placed() == [BUY1]
    assert out["cash"]["kind"] == "cash" and out["cash"]["limit"] == 930.0


def test_a_cash_account_holds_a_buy_its_settled_cash_cannot_cover(world):
    cash_account(world, 929.99)
    tick(world, live_config(), "09:00")
    assert world.broker.placed() == []
    [row] = [r for r in decisions(world, "blocked") if "settled_cash_short" in r["reason"]]
    assert row["symbol"] == "TQQQ" and "needs 930.00" in row["reason"]


def test_the_smaller_of_withdrawable_and_buying_power_is_the_limit(world):
    cash_account(world, 50_000.0, bp=500.0)
    tick(world, live_config(), "09:00")
    assert world.broker.placed() == []


def test_a_margin_account_is_not_held_to_settled_cash(world):
    world.broker.funds = {**world.broker.funds, "cash_available_to_withdraw": 0.0}
    tick(world, live_config(), "09:00")
    assert world.broker.placed() == [BUY1]


def test_unreadable_cash_holds_new_buys_and_never_a_sell(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    world.broker.funds = None
    world.broker.calls.clear()
    out = tick(world, cfg, "09:01")
    assert world.broker.placed("buy") == [] and len(world.broker.placed("sell")) == 1
    assert out["cash"]["readable"] is False
    assert any(r["reason"].startswith("cash_unreadable") for r in decisions(world, "alert"))


def test_a_sale_today_is_unsettled_until_the_next_session(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    world.broker.fill(world.broker.order_id_of("ldr.s"), 96.72)
    tick(world, cfg, "09:02")
    cash_account(world, 2_000.0)
    today = live_tick.check_cash(world.conn, world.broker, DAY)
    assert today["unsettled_proceeds"] == 967.2 and today["limit"] == 1_032.8
    assert live_tick.check_cash(world.conn, world.broker, "2026-11-24")["unsettled_proceeds"] == 0.0


# --------------------------------------------------------------------------- disarm_at
def test_at_disarm_at_the_buys_are_cancelled_while_armed_then_the_loop_disarms(world, monkeypatch):
    cfg = live_config()
    tick(world, cfg, "09:00")  # a buy rests
    events = world.broker.calls
    real = live_loop.uninstall_task
    monkeypatch.setattr(live_loop, "uninstall_task", lambda **kw: (events.append(("disarm",)), real(**kw))[1])
    events.clear()
    out = tick(world, cfg, "20:00")
    assert events[0] == ("cancel", BUY1) and events[-1] == ("disarm",)
    assert out["disarmed"] is True and live_loop.arm_stamp_date() is None
    assert out["passes"] == 2 and live_db.order(world.conn, BUY1)["state"] == "cancelled"


def test_the_tick_journals_its_own_disarm_and_a_stale_record_removal(world):
    cfg = live_config()
    tick(world, cfg, "20:00")
    rows = [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]
    assert [(r["actor"], r["reason"]) for r in rows] == [("ladder-tick", "past_disarm_at")]
    arm("2026-11-20")  # a record dated another day
    tick(world, cfg, "09:00")
    rows = [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]
    assert rows[-1]["actor"] == "ladder-tick" and rows[-1]["reason"] == "record_not_today"
    assert rows[-1]["record_date"] == "2026-11-20"


def test_disarm_never_cancels_a_sell(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    sell = world.broker.placed("sell")
    world.broker.calls.clear()
    tick(world, cfg, "20:00")
    assert all(orders.parse_id(e)["side"] == "buy" for e in world.broker.cancelled())
    open_sell = [r for r in live_db.open_orders(world.conn) if r["side"] == "sell"]
    assert [r["client_id"] for r in open_sell] == sell


def test_a_buy_that_fills_as_it_is_cancelled_still_gets_its_sell_before_disarm(world):
    cfg = live_config()
    tick(world, cfg, "09:00")

    def cancel_loses_the_race(order_id):
        world.broker.fill(order_id, 93.0)  # it filled first
        return {"ok": False, "order_id": order_id, "error": "already filled"}

    world.broker.cancel = cancel_loses_the_race
    out = tick(world, cfg, "20:00")
    assert out["passes"] == 2 and len(lots(world)) == 1 and len(world.broker.placed("sell")) == 1
    assert live_loop.arm_stamp_date() is None


def test_after_the_disarm_the_next_tick_only_reads(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    tick(world, cfg, "20:00")
    world.broker.calls.clear()
    out = tick(world, cfg, "20:01")
    assert world.broker.calls == [] and out["planned"] is False


# --------------------------------------------------------------------------- orphans
def test_other_modules_orders_in_the_account_are_not_orphans(world):
    b = world.broker
    b.hand_order("flies.2026-11-23.abc")
    b.hand_order("meic-1")
    b.hand_order(None)
    b.hand_order("cp-deadbeef", symbol="SPX")
    assert live_tick.sweep_orphans(world.conn, b) == 0
    assert live_tick.read_orphans() == []


def test_a_ladder_order_the_ledger_never_recorded_is_an_orphan_and_is_adopted(world):
    cfg = live_config(dry_run=True)
    oid = world.broker.hand_order(BUY1)  # placed, then the tick died before the ledger write
    assert live_tick.sweep_orphans(world.conn, world.broker) == 1
    assert [o["order_id"] for o in live_tick.read_orphans()] == [oid]
    out = tick(world, cfg, "09:00")
    assert out["orphans"] == 1 and out["reconcile"]["adopted"] == [BUY1]
    assert live_db.order(world.conn, BUY1)["adopted"] == 1
    world.broker.fill(oid, 93.0)
    tick(world, cfg, "09:01")
    assert len(lots(world)) == 1 and live_tick.sweep_orphans(world.conn, world.broker) == 0


def test_an_orphan_sweep_that_cannot_look_is_unknown_and_stops_the_tick(world):
    world.broker.working_error = RuntimeError("no answer")
    out = tick(world, live_config(), "09:00")
    assert out["orphans"] is None and out["skipped"] == "orphan_sweep_unreadable"
    assert world.broker.calls == []


def test_our_order_ids_are_published_for_the_other_loops(world):
    tick(world, live_config(), "09:00")
    tick(world, live_config(), "09:01")
    published = json.loads(
        (_home.state_dir() / "live_known_orders" / "ladder.json").read_text(encoding="utf-8")
    )
    assert published["order_ids"] == [world.broker.order_id_of("ldr.b")]


# --------------------------------------------------------------------------- several funds
def test_each_fund_has_its_own_orders_lots_and_ledger_rows(world):
    cfg = two_fund_config()
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 47.0, 47.1)
    tick(world, cfg, "09:00")
    placed = world.broker.placed("buy")
    assert sorted(orders.parse_id(e)["symbol"] for e in placed) == ["SOXL", "TQQQ"]
    for oid, row in world.broker.book.items():
        world.broker.fill(oid, orders.parse_id(row["external_identifier"])["price"])
    tick(world, cfg, "09:01")
    assert sorted((lot["symbol"], lot["quantity"]) for lot in lots(world)) == [("SOXL", 21), ("TQQQ", 10)]
    sells = {orders.parse_id(e)["lot"] for e in world.broker.placed("sell")}
    assert sells == {"session-TQQQ-2026-11-23-1", "session-SOXL-2026-11-23-1"}
    assert live_db.bought_in_session(world.conn, "session", "SOXL", DAY) == 1


CAPPED = {"lot_dollars": 300, "max_open_lots": 4, "max_open_lots_total": 9, "max_open_dollars": 1200}


def capped(world, **over) -> dict:
    """Two symbols of four 300 lots each under a 1,200 cap, and TQQQ's price held over its steps."""
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 47.0, 47.1)  # SOXL needs a quote to buy (no_fresh_quote)
    return two_fund_config(**{**CAPPED, **over})


def fill_rung(world, symbol, n) -> None:
    [eid] = [e for e in world.broker.placed("buy") if e.startswith(f"ldr.b.{symbol}.20261123.{n}.")][-1:]
    world.broker.fill(world.broker.order_id_of(eid), orders.parse_id(eid)["price"])


def resting(world, side="buy") -> list[tuple[str, int]]:
    found = [orders.parse_id(w["external_identifier"]) for w in world.broker.working_orders()]
    return sorted((p.get("symbol", p.get("lot")), p.get("n", 0)) for p in found if p["side"] == side)


def over_cap_alerts(world) -> list[dict]:
    return [d for d in decisions(world, "alert") if d["reason"] == "over_cap"]


def test_the_total_cap_holds_across_funds(world):
    cfg = capped(world, max_open_lots=1, max_open_lots_total=1)
    tick(world, cfg, "09:00")
    assert resting(world) == [("SOXL", 1), ("TQQQ", 1)]
    fill_rung(world, "TQQQ", 1)
    tick(world, cfg, "09:01")
    assert resting(world) == [] and len(lots(world, "open")) == 1


def test_buys_filled_between_two_ticks_pass_the_cap_once_then_wait_for_a_sale(world):
    """Under 900 open of 1,200 with two more filling before the next tick: both become lots with their sells,
    every other buy is cancelled with one alert, and a sale that makes room brings rungs back that session."""
    cfg = capped(world)
    tick(world, cfg, "09:00")
    assert len(resting(world)) == 8
    for symbol, n in (("TQQQ", 1), ("SOXL", 1), ("TQQQ", 2)):
        fill_rung(world, symbol, n)
    tick(world, cfg, "09:01")
    assert len(resting(world)) == 5 and over_cap_alerts(world) == []  # about 820 open: one more lot fits
    fill_rung(world, "SOXL", 2)
    fill_rung(world, "TQQQ", 3)
    tick(world, cfg, "09:02")
    assert resting(world) == [] and len(lots(world, "open")) == 5
    assert len(resting(world, "sell")) == 5
    [alert] = over_cap_alerts(world)
    assert json.loads(alert["detail"])["limit"] == "max_open_dollars" and alert["occurrences"] == 1
    calls = len([c for c in world.broker.calls if c[0] in ("place", "cancel")])
    tick(world, cfg, "09:03")
    tick(world, cfg, "09:04")
    assert len([c for c in world.broker.calls if c[0] in ("place", "cancel")]) == calls
    for sold, back in ((1, False), (2, True)):
        [sell, *_] = [
            w for w in world.broker.working_orders() if w["external_identifier"].startswith("ldr.s.")
        ]
        world.broker.fill(sell["order_id"], orders.parse_id(sell["external_identifier"])["price"])
        tick(world, cfg, f"09:{10 + sold}")
        assert bool(resting(world)) is back, sold
    assert resting(world)[0][1] > 1 and len(over_cap_alerts(world)) == 1
    again = {e for e in world.broker.placed("buy") if world.broker.placed("buy").count(e) == 2}
    assert again and not any(d["reason"] == "ended_today" for d in decisions(world, "blocked"))


def test_a_cancel_that_fails_over_the_cap_is_asked_again(world, monkeypatch):
    cfg = capped(world, max_open_dollars=600, max_open_lots=2)
    tick(world, cfg, "09:00")
    fill_rung(world, "TQQQ", 1)
    fill_rung(world, "SOXL", 1)
    with monkeypatch.context() as m:
        m.setattr(world.broker, "cancel", lambda _oid: {"ok": False, "error": "busy"})
        tick(world, cfg, "09:01")
    assert resting(world) == [("SOXL", 2), ("TQQQ", 2)]
    fill_rung(world, "TQQQ", 2)  # and one fills while its cancel is refused
    tick(world, cfg, "09:02")
    assert resting(world) == [] and len(lots(world, "open")) == len(resting(world, "sell")) == 3


def test_over_the_cap_a_part_filled_buy_does_not_wait(world):
    cfg = capped(world, max_open_dollars=600, max_open_lots=2)
    tick(world, cfg, "09:00")
    [eid] = [e for e in world.broker.placed("buy") if e.startswith("ldr.b.TQQQ.20261123.2.")]
    fill_rung(world, "TQQQ", 1)
    fill_rung(world, "SOXL", 1)
    world.broker.part_fill(world.broker.order_id_of(eid), orders.parse_id(eid)["price"], 1)
    tick(world, cfg, "09:01")
    assert resting(world) == []
    tick(world, cfg, "09:02")
    assert sorted(x["quantity"] for x in lots(world, "open"))[0] == 1 and len(resting(world, "sell")) == 3


def test_the_cap_rule_journals_its_boundary_once(world):
    tick(world, live_config(), "09:00")
    tick(world, live_config(), "09:01")
    sql = "SELECT break_date FROM measurement_breaks WHERE key = 'cap_on_fills'"
    assert [r[0] for r in world.conn.execute(sql)] == [DAY]


def test_a_ladder_of_its_own_is_in_the_sizing_journal_and_none_leaves_it_as_it_was(world):
    from cherrypick.ladder import changes

    live = live_config()["live"]
    plain = live_tick._limits_value(live)
    assert plain == live_tick._limits_value({**live, "ladders": {"_note": "none"}})
    own = live_tick._limits_value({**live, "ladders": {"TQQQ": {"lot_dollars": 150, "enabled": False}}})
    assert own == plain + "; TQQQ enabled=False,lot_dollars=150"
    assert changes._limits(own) == changes._limits(plain)


# --------------------------------------------------------------------------- the ledger
def test_no_account_number_is_stored_anywhere(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    world.conn.commit()
    raw = pathlib.Path(world.conn.execute("PRAGMA database_list").fetchone()[2])
    blob = b"".join(p.read_bytes() for p in raw.parent.glob(raw.name + "*"))
    assert ACCOUNT.encode() not in blob and b"****0000" in blob
    log = live_tick.log_file().read_text(encoding="utf-8")
    assert ACCOUNT not in log


def test_the_live_file_is_not_the_paper_file():
    assert live_db.live_db_path().endswith("live_trades.db")
    assert "paper_trades" not in live_db.live_db_path()


def test_the_live_file_reads_with_the_paper_readers(world):
    from cherrypick.ladder import db as paper_db

    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    assert [lot["position_id"] for lot in paper_db.open_lots(world.conn)] == ["session:TQQQ:2026-11-23:1"]


def test_every_tick_leaves_an_iteration_row(world):
    tick(world, live_config(dry_run=True), "09:00")
    tick(world, live_config(), "07:00")
    phases = [r[0] for r in world.conn.execute("SELECT phase FROM ladder_loop_iterations ORDER BY id")]
    assert phases == ["dry_run", "reconcile"]


# --------------------------------------------------------------------------- the adapter
class Sdk:
    """What the fake SDK shows: the submissions it took, and the switch for an unreadable order list."""

    def __init__(self):
        self.submitted: list[str] = []
        self.orders_error: Exception | None = None
        self.hook = None


@pytest.fixture
def adapter(world, monkeypatch):
    """The real `BrokerAdapter` over a fake SDK (`_ensure`, `build_order` and the seam calls replaced)."""
    sdk = Sdk()

    async def place_order(account, session, order, *, live, serialize=None, deploy_limit_pct=None):
        sdk.submitted.append(order["external_identifier"])
        if sdk.hook:
            sdk.hook(order)
        return {"ok": True, "dry_run": not live, "response": {"order": {"id": 5000 + len(sdk.submitted)}}}

    async def orders_today(account, session):
        if sdk.orders_error:
            raise sdk.orders_error
        return []

    async def working_orders(account, session):
        return []

    async def positions(account, session):
        return []

    async def cash_funds(account, session):
        return {"margin_or_cash": "Margin", "cash_balance": 0.0, "cash_available_to_withdraw": 0.0,
                "equity_buying_power": 0.0, "pending_cash": 0.0}  # fmt: skip

    def ensure(self):
        self._account, self._session, self._resolved_for = "acct", "sess", ACCOUNT

    monkeypatch.setattr(core_broker, "place_order", place_order)
    monkeypatch.setattr(core_broker, "orders_today", orders_today)
    monkeypatch.setattr(core_broker, "working_orders", working_orders)
    monkeypatch.setattr(core_broker, "positions", positions)
    monkeypatch.setattr(core_broker, "cash_funds", cash_funds)
    monkeypatch.setattr(core_broker, "build_order", lambda spec: spec)
    monkeypatch.setattr(live_tick.BrokerAdapter, "_ensure", ensure)
    sdk.place_order = place_order
    return sdk


def make_adapter(cfg):
    broker = live_tick.BrokerAdapter(cfg)
    broker.gate_when = at("09:00")
    return broker


def buy_spec(symbol="TQQQ", eid="ldr.b.TQQQ.20261123.1.10x9300"):
    return orders.buy_spec(symbol, 10, 93.0, eid)


SELL = "ldr.s.lot-1.10x9672"


def test_the_adapter_refuses_a_live_placement_while_dry_run_is_on(world, adapter):
    res = make_adapter(live_config(dry_run=True)).place(buy_spec(), True)
    assert res["ok"] is False and "live.dry_run" in " ".join(res["unmet_gates"]) and adapter.submitted == []


def test_the_adapter_validates_a_dry_run_intent_through_the_brokers_own_dry_run(world, adapter):
    """The validate-only check is core's dry run: it reaches the broker with live false while
    `live.dry_run` is on, and the same adapter still refuses the live submission."""
    calls = []

    async def place_order(account, session, order, *, live, serialize=None, deploy_limit_pct=None):
        calls.append(live)
        return {"ok": True, "dry_run": not live, "response": {"fee_calculation": {"total_fees": "0.01"}}}

    import cherrypick.core.broker as core_broker_mod

    core_broker_mod.place_order, saved = place_order, core_broker_mod.place_order
    try:
        broker = make_adapter(live_config(dry_run=True))
        res = broker.place(buy_spec(), False)
        assert res["ok"] is True and calls == [False]
        assert live_tick._validation(res)["fees"] == {"total_fees": "0.01"}
        assert broker.place(buy_spec(), True)["ok"] is False and calls == [False]  # live still refused
    finally:
        core_broker_mod.place_order = saved


def test_the_adapter_places_when_dry_run_is_off_and_every_gate_holds(world, adapter):
    res = make_adapter(live_config()).place(buy_spec(), True)
    assert (
        res["ok"] and res["order_id"] == "5001" and adapter.submitted == [buy_spec()["external_identifier"]]
    )


def test_a_gate_flipped_mid_tick_blocks_the_next_placement(world, adapter):
    cfg = two_fund_config()
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 47.0, 47.1)  # SOXL needs a quote to buy (no_fresh_quote)
    adapter.hook = lambda order: disarm()  # the arm record goes right after the first order is taken
    out = live_tick.run_once(
        cfg, broker_factory=live_tick.BrokerAdapter, conn=world.conn, cache_path=world.cache.path,
        when=at("09:00"), designated=ACCOUNT,
    )  # fmt: skip
    assert len(adapter.submitted) == 1
    [refused] = decisions(world, "refused")
    assert out["failed"] == 1 and "arm.record" in refused["detail"]


def test_a_sell_passes_the_halt_flag_a_buy_does_not(world, adapter):
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    broker = make_adapter(live_config())
    assert broker.place(buy_spec(), True)["ok"] is False
    assert broker.place(orders.sell_spec("TQQQ", 10, 96.72, SELL), True)["ok"] is True


def test_a_sell_is_refused_once_the_arm_is_gone(world, adapter):
    broker = make_adapter(live_config())
    disarm()
    assert broker.place(orders.sell_spec("TQQQ", 10, 96.72, SELL), True)["ok"] is False
    assert adapter.submitted == []


def test_an_uncertain_submit_is_held_across_processes(world, adapter, monkeypatch):
    cfg = two_fund_config()
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 47.0, 47.1)  # SOXL needs a quote to buy (no_fresh_quote)

    async def raises(*a, **k):
        adapter.orders_error = TimeoutError("the read-back fails too")
        raise TimeoutError("no answer")

    monkeypatch.setattr(core_broker, "place_order", raises)
    out = live_tick.run_once(
        cfg, broker_factory=live_tick.BrokerAdapter, conn=world.conn, cache_path=world.cache.path,
        when=at("09:00"), designated=ACCOUNT,
    )  # fmt: skip
    # the first placement was uncertain, so the second was not even tried
    assert out["failed"] == 2 and out["placed"] == 0
    held = live_tick.read_held()
    assert len(held["unresolved"]) == 1 and pathlib.Path(live_tick.hold_path()).exists()
    status = live_loop.status(cfg, designated=ACCOUNT, when=at("09:01"))
    assert status["held"]["unresolved"] == held["unresolved"]

    # the next minute is a new process: a new adapter reads the hold from disk and submits nothing
    monkeypatch.setattr(core_broker, "place_order", adapter.place_order)
    res = make_adapter(cfg).place(buy_spec(), True)
    assert res["ok"] is False and res.get("uncertain") and adapter.submitted == []


# --------------------------------------------------------------------------- the commands
def test_status_says_the_order_path_exists_and_whether_it_is_dry(world):
    status = live_loop.status(live_config(dry_run=True), designated=ACCOUNT, when=at("09:00"))
    assert status["order_path"] is True and status["dry_run"] is True and status["mode"] == "dry-run"
    assert "dry-run" in status["note"] and status["held"] == {"unresolved": [], "unrecorded": {}}
    status = live_loop.status(live_config(dry_run=False), designated=ACCOUNT, when=at("09:00"))
    assert status["mode"] == "live" and status["dry_run"] is False
    assert status["ready"] is True  # ready still reflects the gates


def test_ready_still_reflects_the_gates_in_dry_run(world):
    disarm()
    status = live_loop.status(live_config(dry_run=True), designated=ACCOUNT, when=at("09:00"))
    assert status["ready"] is False and status["unmet_gates"] == ["arm.record"]


def test_once_through_the_command_runs_the_tick(world, capsys, monkeypatch, tmp_path):
    cfg = live_config(dry_run=True)
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    seen = {}

    def fake_run_once(config, **kw):
        seen["config"] = config
        return {"ok": True, "order_path": True}

    monkeypatch.setattr(live_tick, "run_once", fake_run_once)
    assert live_loop.main(["--config", str(path), "--once"]) == 0
    assert seen["config"]["live"]["dry_run"] is True
    assert json.loads(capsys.readouterr().out)["order_path"] is True


# --------------------------------------------------------------------------- the standing arm
LATER = "2026-11-25"  # the Wednesday after DAY, a trading day
BUY_LATER = "ldr.b.TQQQ.20261125.1.10x9300"


def arm_standing(day: str = DAY, *, dry_run: bool = False) -> None:
    _live.write_arm_record(
        "ladder",
        date=day,
        at="t",
        armed_by="test",
        stamp={"persists": True, "dry_run": dry_run, "symbols": COVERED},
    )


@pytest.fixture
def standing(world):
    world.cache.summary("TQQQ", LATER, prev_day_close=100.0)
    arm_standing(DAY)
    return world


def disarm_reasons() -> list:
    return [r.get("reason") for r in _live.arm_events("ladder") if r.get("event") == "disarm"]


def test_a_standing_arm_is_not_removed_on_a_later_trading_day_and_plans(standing):
    out = tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []
    assert out["armed_today"] is True
    assert standing.broker.placed("buy") == [BUY_LATER]


def test_a_standing_arm_does_nothing_on_a_weekend(standing):
    out = tick(standing, live_config(arm_persists=True), "09:00", day="2026-11-28")
    assert out["skipped"] == "not_a_trading_day" and standing.broker.calls == []
    assert live_loop.arm_stamp_date() == DAY


def test_at_disarm_at_a_standing_arm_cancels_the_buys_and_stays_armed(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    out = tick(standing, cfg, "20:00", day=LATER)
    assert standing.broker.cancelled() == [BUY_LATER]
    assert "disarmed" not in out
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []


def test_a_standing_arm_never_cancels_a_sell(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    standing.broker.fill(standing.broker.order_id_of("ldr.b"), 93.0)
    tick(standing, cfg, "09:01", day=LATER)
    [sell] = standing.broker.placed("sell")
    tick(standing, cfg, "20:00", day=LATER)
    tick(standing, cfg, "20:10", day=LATER)
    assert standing.broker.cancelled() == [] and sell not in standing.broker.cancelled()


def test_a_standing_arm_after_disarm_at_places_no_buy(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "20:00", day=LATER)
    tick(standing, cfg, "20:20", day=LATER)
    assert standing.broker.placed("buy") == []
    assert live_loop.arm_stamp_date() == DAY


def test_before_session_start_a_standing_arm_only_reconciles(standing):
    out = tick(standing, live_config(arm_persists=True), "07:30", day=LATER)
    assert standing.broker.calls == [] and out["planned"] is False
    assert live_loop.arm_stamp_date() == DAY


def test_switching_arm_persists_off_removes_a_standing_record_dated_another_day(standing):
    tick(standing, live_config(arm_persists=False), "09:00", day=LATER)
    assert live_loop.arm_stamp_date() is None and disarm_reasons() == ["record_not_today"]
    assert standing.broker.placed("buy") == []


def test_a_record_from_before_arm_persists_was_set_is_removed_as_stale(world):
    world.cache.summary("TQQQ", LATER, prev_day_close=100.0)
    arm(DAY)  # unstamped: armed under the per-day wording
    tick(world, live_config(arm_persists=True), "09:00", day=LATER)
    assert live_loop.arm_stamp_date() is None and disarm_reasons() == ["record_not_today"]


@pytest.mark.parametrize("armed_on", [DAY, "2026-11-20"])
def test_a_standing_arm_armed_in_dry_run_is_removed_when_dry_run_goes_live(world, armed_on):
    arm_standing(armed_on, dry_run=True)
    out = tick(world, live_config(arm_persists=True, dry_run=False), "09:00")
    assert live_loop.arm_stamp_date() is None and disarm_reasons() == ["dry_run_went_live"]
    assert world.broker.calls == [] and out["disarmed"] is True


def test_a_standing_arm_armed_live_stands_when_dry_run_comes_back_on(standing):
    tick(standing, live_config(arm_persists=True, dry_run=True), "09:00", day=LATER)
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []


def test_a_blocking_gate_off_ends_a_standing_arm(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)  # a buy rests
    standing.broker.calls.clear()
    out = tick(standing, live_config(arm_persists=True, enabled=False), "09:05", day=LATER)
    assert live_loop.arm_stamp_date() is None and disarm_reasons() == ["gate_off"]
    assert out["disarmed"] is True and out["unmet_gates"] == ["live.enabled"]
    assert out["buys_left"] == 0 and standing.broker.calls == [("cancel", BUY_LATER)]


# --------------------------------------------------------------------------- a disarm cancels what rests
def mark(hhmm: str = "09:05", day: str = LATER) -> None:
    assert _live.mark_disarming("ladder", at=at(hhmm, day).isoformat(), actor="live-loop-disarm")


def cancel_loses_the_race(w):
    def cancel(order_id):
        w.broker.calls.append(("cancel", w.broker.book[order_id]["external_identifier"]))
        w.broker.fill(order_id, 93.0)
        return {"ok": False, "order_id": order_id, "error": "already filled"}

    return cancel


def alerts(w) -> list[str]:
    return [r["reason"] for r in decisions(w, "alert")]


def test_a_disarm_cancels_the_resting_buy_then_the_arm_ends(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    mark()
    out = tick(standing, cfg, "09:06", day=LATER)
    assert standing.broker.cancelled() == [BUY_LATER] and standing.broker.placed("buy") == [BUY_LATER]
    assert out["disarmed"] is True and live_loop.arm_stamp_date() is None
    [row] = [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]
    assert row["actor"] == "live-loop-disarm"
    assert alerts(standing) == []


def test_a_buy_that_fills_during_a_disarm_gets_its_lot_and_sell(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    mark()
    standing.broker.cancel = cancel_loses_the_race(standing)
    out = tick(standing, cfg, "09:06", day=LATER)
    assert len(lots(standing, "open")) == 1 and len(standing.broker.placed("sell")) == 1
    assert out["disarmed"] is True


@pytest.mark.parametrize("live_on", [True, False])
def test_a_part_filled_buy_in_a_disarm_is_a_smaller_lot(standing, live_on):
    """Its rest is cancelled at once, without the part-fill wait. With live off the lot gets an alert."""
    tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    row = standing.broker.book[standing.broker.order_id_of("ldr.b")]
    row["fills"] = [{"quantity": "4", "fill_price": "93.0", "filled_at": "2026-11-25T09:04:00-05:00"}]
    standing.broker.shares["TQQQ"] = 4
    mark()
    out = tick(standing, live_config(arm_persists=True, enabled=live_on), "09:05", day=LATER)
    [lot] = lots(standing, "open")
    assert lot["quantity"] == 4 and standing.broker.cancelled() == [BUY_LATER]
    assert len(standing.broker.placed("sell")) == (1 if live_on else 0) and out["disarmed"] is True
    assert (f"lot_without_sell {lot['position_id']}" in alerts(standing)) is not live_on


def test_a_disarm_never_cancels_a_sell(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    standing.broker.fill(standing.broker.order_id_of("ldr.b"), 93.0)
    tick(standing, cfg, "09:01", day=LATER)
    mark()
    tick(standing, cfg, "09:06", day=LATER)
    assert all(orders.parse_id(e)["side"] == "buy" for e in standing.broker.cancelled())
    assert [r["side"] for r in live_db.open_orders(standing.conn)] == ["sell"]


def test_a_disarm_cancels_even_when_a_halt_keeps_resting_buys(standing, managed_home):
    cfg = live_config(arm_persists=True, on_halt={"resting_entries": "keep"})
    tick(standing, cfg, "09:00", day=LATER)
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    tick(standing, cfg, "09:01", day=LATER)
    assert standing.broker.cancelled() == []  # the halt keeps it
    mark()
    tick(standing, cfg, "09:06", day=LATER)
    assert standing.broker.cancelled() == [BUY_LATER]


def test_a_refused_cancel_keeps_the_disarm_going_and_is_alerted_after_five_minutes(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    mark()
    real = standing.broker.cancel
    standing.broker.cancel = lambda order_id: {"ok": False, "order_id": order_id, "error": "no"}
    out = tick(standing, cfg, "09:06", day=LATER)
    assert out["buys_left"] == 1 and "disarmed" not in out and live_loop.arm_stamp_date() == DAY
    assert "disarm_slow" not in alerts(standing)
    tick(standing, cfg, "09:10", day=LATER)
    assert alerts(standing).count("disarm_slow") == 1
    assert standing.broker.placed("buy") == [BUY_LATER]
    standing.broker.cancel = real
    assert tick(standing, cfg, "09:11", day=LATER)["disarmed"] is True


def test_a_cancel_the_broker_has_only_accepted_is_waited_for(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    mark()

    def accepted(order_id):
        standing.broker.book[order_id]["status"] = "Cancel Requested"
        return {"ok": True, "order_id": order_id}

    standing.broker.cancel = accepted
    out = tick(standing, cfg, "09:06", day=LATER)
    assert out["buys_left"] == 1 and live_loop.arm_stamp_date() == DAY


@pytest.mark.parametrize("fault", ["working_error", "orders_error"])
def test_an_unreadable_broker_keeps_the_disarm_going(standing, fault):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    mark()
    setattr(standing.broker, fault, RuntimeError("down"))
    out = tick(standing, cfg, "09:20", day=LATER)
    assert "disarmed" not in out and live_loop.arm_stamp_date() == DAY
    assert "disarm_slow" in alerts(standing)


def test_a_mark_left_by_a_dead_supervisor_buys_nothing_the_next_day(standing):
    mark(day=DAY)
    out = tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    assert standing.broker.placed() == [] and out["disarmed"] is True


def test_arming_again_during_a_disarm_buys_again(standing):
    cfg = live_config(arm_persists=True)
    mark()
    arm_standing(LATER)
    out = tick(standing, cfg, "09:06", day=LATER)
    assert standing.broker.placed("buy") == [BUY_LATER] and "disarmed" not in out


def test_an_arm_given_while_the_last_disarm_finishes_is_not_removed(standing, monkeypatch):
    """The tick read the mark; a person armed again before it ended. The new record is theirs."""
    cfg = live_config(arm_persists=True)
    mark()
    real = live_tick._buys_left
    monkeypatch.setattr(live_tick, "_buys_left", lambda c, b: (arm_standing(LATER), real(c, b))[1])
    out = tick(standing, cfg, "09:06", day=LATER)
    assert out["disarmed"] is False and live_loop.arm_stamp_date() == LATER


def test_a_per_day_arm_ends_early_the_same_way(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    mark(day=DAY)
    tick(world, cfg, "09:06")
    assert world.broker.cancelled() == [BUY1] and live_loop.arm_stamp_date() is None


def test_a_mark_in_dry_run_ends_the_arm_and_asks_the_broker_nothing(standing):
    mark()
    out = tick(standing, live_config(arm_persists=True, dry_run=True), "09:06", day=LATER)
    assert out["disarmed"] is True and standing.broker.calls == []


def test_the_adapter_refuses_a_buy_and_passes_a_sell_once_marked(standing):
    mark(day=LATER)
    cfg = live_config(arm_persists=True)
    unmet = [g for g in live_loop.gates_now(cfg, when=at("09:06", LATER)) if not g.ok]
    assert [(g.name, g.blocks) for g in unmet] == [("arm.disarming", "new_buys")]


# ... and with live switched off, it cancels and records, and places nothing
def test_live_switched_off_cancels_and_alerts_a_late_fill_with_no_sell(standing):
    tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    standing.broker.cancel = cancel_loses_the_race(standing)
    out = tick(standing, live_config(arm_persists=True, enabled=False), "09:05", day=LATER)
    [lot] = lots(standing, "open")
    assert standing.broker.placed("sell") == []
    assert f"lot_without_sell {lot['position_id']}" in alerts(standing)
    assert out["disarmed"] is True and disarm_reasons() == ["gate_off"]


def test_switching_live_back_on_mid_way_does_not_resume_the_arm(standing):
    tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    real = standing.broker.cancel
    standing.broker.cancel = lambda order_id: {"ok": False, "order_id": order_id, "error": "no"}
    tick(standing, live_config(arm_persists=True, enabled=False), "09:05", day=LATER)
    standing.broker.cancel = real
    out = tick(standing, live_config(arm_persists=True), "09:06", day=LATER)
    assert standing.broker.placed("buy") == [BUY_LATER] and out["disarmed"] is True


def test_live_switched_off_never_cancels_a_sell(standing):
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=LATER)
    standing.broker.fill(standing.broker.order_id_of("ldr.b"), 93.0)
    tick(standing, cfg, "09:01", day=LATER)
    before = standing.broker.cancelled()
    out = tick(standing, live_config(arm_persists=True, enabled=False), "09:05", day=LATER)
    [sell] = standing.broker.placed("sell")
    assert sell not in standing.broker.cancelled()[len(before) :] and out["disarmed"] is True
    assert sell in {r["client_id"] for r in live_db.open_orders(standing.conn)}


def test_a_fill_found_before_the_session_keeps_the_arm_until_its_sell_rests(standing):
    """The supervisor's first tick is at 08:00 and `session_start` is 08:15: a pass between them records a
    fill and can place no sell, so ending the arm there would leave the lot with none."""
    cfg = live_config(arm_persists=True)
    tick(standing, cfg, "09:00", day=DAY)
    mark("19:00", DAY)
    standing.broker.fill(standing.broker.order_id_of("ldr.b"), 93.0)  # and no tick ran again that day
    out = tick(standing, cfg, "08:05", day=LATER)
    assert len(lots(standing, "open")) == 1 and "disarmed" not in out and live_loop.arm_stamp_date() == DAY
    out = tick(standing, cfg, "08:15", day=LATER)
    assert len(standing.broker.placed("sell")) == 1 and out["disarmed"] is True
    assert standing.broker.placed("buy") == [BUY1]


@pytest.mark.parametrize("also_off", [False, True])
def test_a_disarm_that_dry_run_overtakes_says_a_buy_was_left(standing, also_off):
    tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    mark()
    cfg = live_config(arm_persists=True, dry_run=True, enabled=not also_off)
    out = tick(standing, cfg, "09:06", day=LATER)
    assert out["disarmed"] is True and standing.broker.cancelled() == []
    assert alerts(standing) == ["disarm_in_dry_run"]


def test_a_per_day_arm_switched_off_loses_its_buy_and_keeps_its_record(world):
    tick(world, live_config(), "09:00")
    out = tick(world, live_config(enabled=False), "09:05")
    assert world.broker.cancelled() == [BUY1] and world.broker.placed("sell") == []
    assert live_loop.arm_stamp_date() == DAY and "disarmed" not in out


def test_a_hand_order_is_never_cancelled_by_a_switch_off(standing):
    oid = standing.broker.hand_order("cp-mine")
    tick(standing, live_config(arm_persists=True, enabled=False), "09:05", day=LATER)
    assert not standing.broker.book[oid]["terminal"]


def test_arm_persists_switched_off_cancels_what_a_standing_arm_left(standing):
    tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    tick(standing, live_config(arm_persists=False), "09:05", day=LATER)
    assert standing.broker.cancelled() == [BUY_LATER]
    assert live_loop.arm_stamp_date() is None and disarm_reasons() == ["record_not_today"]


def test_an_unreadable_keyring_blocks_the_tick_but_keeps_a_standing_arm(standing, monkeypatch):
    monkeypatch.setattr(live_loop, "_designated", lambda: None)  # the keyring could not be read
    out = live_tick.run_once(
        live_config(arm_persists=True), broker=standing.broker, conn=standing.conn,
        cache_path=standing.cache.path, when=at("09:00", LATER), designated="",
    )  # fmt: skip
    assert out["skipped"] == "gates_unmet" and "disarmed" not in out
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []
    assert standing.broker.calls == []


def test_an_unreadable_suite_config_blocks_the_tick_but_keeps_a_standing_arm(standing, managed_home):
    (managed_home / "config.json").write_text('{"modules": {"ladder": {"enab', encoding="utf-8")  # mid-write
    out = tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    assert out["skipped"] == "gates_unmet" and "disarmed" not in out
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []


def test_the_module_switched_off_in_a_readable_suite_config_ends_a_standing_arm(standing, managed_home):
    (managed_home / "config.json").write_text(
        json.dumps({"modules": {"ladder": {"enabled": False}}}), encoding="utf-8"
    )
    out = tick(standing, live_config(arm_persists=True), "09:00", day=LATER)
    assert out["disarmed"] is True and disarm_reasons() == ["gate_off"]


def test_an_attestation_emptied_ends_a_standing_arm(standing):
    out = tick(standing, live_config(arm_persists=True, gate0_confirmed=""), "09:00", day=LATER)
    assert out["disarmed"] is True and disarm_reasons() == ["gate_off"]


def test_a_bad_limit_blocks_the_tick_but_keeps_a_standing_arm(standing):
    out = tick(standing, live_config(arm_persists=True, lot_dollars=0), "09:00", day=LATER)
    assert out["skipped"] == "gates_unmet" and "disarmed" not in out
    assert live_loop.arm_stamp_date() == DAY


def test_a_failed_read_at_disarm_at_keeps_a_standing_arm(standing, managed_home):
    """The per-day arm disarms past disarm_at with a gate unmet, so the watchdog does not read a record
    that outlived its day as a failed stop. A standing record outlives every day by design."""
    (managed_home / "config.json").write_text('{"modules": {"ladder": {"enab', encoding="utf-8")  # mid-write
    out = tick(standing, live_config(arm_persists=True), "20:00", day=LATER)
    assert out["skipped"] == "gates_unmet" and "disarmed" not in out
    assert live_loop.arm_stamp_date() == DAY and disarm_reasons() == []


# --------------------------------------------------------------------------- #2014: the reference close
def test_the_reference_close_is_one_figure_a_session_so_a_resting_buy_is_not_moved(world):
    # 12-08: the cache read 33.36, then 33.476 from 09:30, then 33.36 again. One level all day.
    cfg = live_config()
    tick(world, cfg, "08:20")
    assert world.broker.placed("buy") == [BUY1]
    world.cache.summary("TQQQ", DAY, prev_day_close=101.0)  # the cache's figure moves at 09:30
    for hhmm in ("09:30", "09:31"):
        tick(world, cfg, hhmm)
    world.cache.summary("TQQQ", DAY, prev_day_close=100.0)  # and back at 16:00
    for hhmm in ("16:00", "19:59"):
        tick(world, cfg, hhmm)
    assert world.broker.placed("buy") == [BUY1] and world.broker.cancelled() == []
    assert not any(d["reason"] == "ended_today" for d in decisions(world, "blocked"))


def test_each_session_latches_its_own_reference_close(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    assert live_db.reference_latch(world.conn, "TQQQ", DAY) == 100.0
    world.cache.summary("TQQQ", DAY, prev_day_close=90.0)  # moved later the same day: the latch stands
    tick(world, cfg, "09:01")
    assert live_db.reference_latch(world.conn, "TQQQ", DAY) == 100.0
    nxt = "2026-11-24"
    arm(nxt)
    world.cache.summary("TQQQ", nxt, prev_day_close=90.0)
    tick(world, cfg, "09:00", day=nxt)
    assert live_db.reference_latch(world.conn, "TQQQ", nxt) == 90.0


def test_a_figure_read_before_session_start_is_not_latched(world):
    cfg = live_config()
    tick(world, cfg, "07:30")
    assert live_db.reference_latch(world.conn, "TQQQ", DAY) is None


# --------------------------------------------------------------------------- #2014: the breaker's mark
def _hold_a_lot(world, cfg):
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    tick(world, cfg, "09:01")
    assert len(lots(world)) == 1


def _breaker_rows(world, reason="breaker_no_mark"):
    return [d for d in decisions(world, "blocked") if d["reason"] == reason]


def test_a_held_lot_is_marked_at_a_bid_a_few_minutes_old_not_tripped_on_no_quote(world):
    cfg = live_config()
    _hold_a_lot(world, cfg)
    world.cache.quote("TQQQ", 95.0, 95.1, age=300)  # older than the 120 s gate, inside 900 s
    tick(world, cfg, "09:02")
    assert _breaker_rows(world) == []


def test_a_held_lot_with_no_bid_inside_the_overnight_age_still_trips_the_breaker(world):
    cfg = live_config()
    _hold_a_lot(world, cfg)
    world.cache.quote("TQQQ", 95.0, 95.1, age=1000)  # past 900 s: no mark, and it fails closed
    tick(world, cfg, "09:02")
    rows = _breaker_rows(world)
    assert len(rows) == 1 and _breaker_rows(world, "drawdown_breaker") == []
    detail = json.loads(rows[0]["detail"])
    assert detail["reason"] == "no_mark" and detail["missing"] == ["TQQQ"]


def test_a_breaker_tripped_on_figures_records_them(world):
    cfg = live_config(drawdown_breaker_frac=0.01)
    _hold_a_lot(world, cfg)
    world.cache.quote("TQQQ", 60.0, 60.1)
    tick(world, cfg, "09:02")
    rows = _breaker_rows(world, "drawdown_breaker")
    assert len(rows) == 1
    detail = json.loads(rows[0]["detail"])
    assert detail["tripped"] and detail["unrealized"] < detail["limit"] < 0


# --------------------------------------------------------------------------- #2014: the sizing break
def _break_rows(world):
    return [
        dict(r)
        for r in world.conn.execute("SELECT * FROM measurement_breaks WHERE key = 'live_limits' ORDER BY id")
    ]


def test_a_sizing_edit_journals_one_live_limits_break(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    [first] = _break_rows(world)
    assert first["old_value"] is None and first["new_value"].startswith("lot_dollars 1000;")
    tick(world, cfg, "09:01")
    assert len(_break_rows(world)) == 1  # unchanged: no row
    nxt = "2026-11-24"
    arm(nxt)
    world.cache.summary("TQQQ", nxt, prev_day_close=100.0)
    tick(world, live_config(lot_dollars=300), "09:00", day=nxt)
    rows = _break_rows(world)
    assert len(rows) == 2 and rows[1]["old_value"] == first["new_value"]
    assert rows[1]["break_date"] == nxt and rows[1]["new_value"].startswith("lot_dollars 300;")


def test_the_limits_string_matches_the_one_already_in_a_ledger(world):
    live = live_config(
        lot_dollars=300,
        max_open_lots=4,
        max_open_lots_total=4,
        max_open_lots_per_group=4,
        max_open_dollars=1200,
    )["live"]
    assert live_tick._limits_value(live) == (
        "lot_dollars 300; max_open_lots 4; max_open_lots_total 4; "
        "max_open_lots_per_group 4; max_open_dollars 1200"
    )


# --------------------------------------------------------------------------- no buy on a stale quote
# #2186 item 11: a fund with no quote inside 900 s (the breaker mark's overnight bound) takes no new
# buy, journalled as `no_fresh_quote`; resting buys stay; sells and reconcile run as before. The
# gate's first tick journals one measurement break.


def test_a_stale_quote_places_no_buy_and_journals_why(world):
    world.cache.quote("TQQQ", 95.0, 95.1, age=1000)
    tick(world, live_config(), "09:00")
    assert world.broker.placed() == []
    blocked = decisions(world, "blocked")
    assert any(d["symbol"] == "TQQQ" and "no_fresh_quote" in (d["reason"] or "") for d in blocked)


def test_a_quote_inside_900s_still_buys(world):
    world.cache.quote("TQQQ", 95.0, 95.1, age=600)
    tick(world, live_config(), "09:00")
    assert world.broker.placed() == [BUY1]


def test_a_stale_quote_keeps_the_resting_buy_and_the_sell_and_reconcile_run(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    world.broker.fill(world.broker.order_id_of("ldr.b"), 93.0)
    world.cache.quote("TQQQ", 95.0, 95.1, age=1000)
    out = tick(world, cfg, "09:01")
    [lot] = lots(world)  # the fill is reconciled on the stale cache
    assert lot["status"] == "open"
    assert world.broker.placed("sell"), "the lot's sell is placed"
    assert world.broker.cancelled() == []
    assert out["failed"] == 0


def test_the_gate_journals_its_boundary_once(world):
    cfg = live_config()
    tick(world, cfg, "09:00")
    tick(world, cfg, "09:01")
    sql = "SELECT break_date, key FROM measurement_breaks WHERE key = 'stale_quote_gate'"
    rows = list(world.conn.execute(sql))
    assert [tuple(r) for r in rows] == [(DAY, "stale_quote_gate")]


@pytest.mark.parametrize("rule, cancels", [(None, 1), ("cancel", 1), ("keep", 0)])
def test_the_tick_applies_on_halt_to_a_resting_buy(world, rule, cancels):
    cfg = live_config(dry_run=False)
    cfg["live"].pop("on_halt", None)
    if rule:
        cfg["live"]["on_halt"] = {"resting_entries": rule}
    tick(world, cfg, "09:00")
    assert len(world.broker.placed("buy")) == 1
    _home.halt_flag_path().parent.mkdir(parents=True, exist_ok=True)
    _home.halt_flag_path().touch()
    tick(world, cfg, "09:01")
    assert len([c for c in world.broker.calls if c[0] == "cancel"]) == cancels
    assert len(world.broker.placed("buy")) == 1


# --------------------------------------------------------------------------- a part-filled buy
# Its rest is cancelled PART_FILL_WAIT_SECONDS after the ledger first saw the fill, so its shares become a
# lot and get their sell; until then nothing else is bought at its level.
def part_filled(w, cfg, qty=7):
    """One buy part-filled and seen so at 09:01. Returns its broker id."""
    tick(w, cfg, "09:00")
    oid = w.broker.order_id_of("ldr.b.TQQQ.20261123.1.")
    w.broker.part_fill(oid, 93.0, qty)
    tick(w, cfg, "09:01")
    return oid


def buy_row(w):
    return live_db.order(w.conn, BUY1)


def test_a_working_buys_fills_are_recorded_and_its_clock_never_moves(world):
    cfg = live_config()
    oid = part_filled(world, cfg)
    row = buy_row(world)
    assert (row["filled_shares"], row["fill_price"], row["final"]) == (7, 93.0, 0)
    assert row["part_filled_at"] == at("09:01").isoformat(timespec="seconds") and row["filled_at"]
    assert lots(world) == []
    world.broker.part_fill(oid, 93.0, 8)
    tick(world, cfg, "09:02")
    assert buy_row(world)["filled_shares"] == 8
    assert buy_row(world)["part_filled_at"] == row["part_filled_at"]


def test_a_ledger_from_before_the_clock_gains_its_column(tmp_path):
    path = str(tmp_path / "old.db")
    conn = live_db.connect(path)
    conn.execute("ALTER TABLE ladder_orders DROP COLUMN part_filled_at")
    conn.commit()
    conn.close()
    names = [r[1] for r in live_db.connect(path).execute("PRAGMA table_info(ladder_orders)")]
    assert "part_filled_at" in names


def test_the_rest_is_cancelled_after_the_wait_and_the_smaller_lot_gets_its_sell(world):
    cfg = live_config()
    part_filled(world, cfg)
    tick(world, cfg, "09:02")
    assert world.broker.cancelled() == []
    tick(world, cfg, "09:03")
    assert world.broker.cancelled() == [BUY1] and world.broker.placed("sell") == []
    tick(world, cfg, "09:04")
    [lot] = lots(world)
    assert (lot["quantity"], lot["entry_value"]) == (7, -651.0)
    [sell] = world.broker.placed("sell")
    assert orders.parse_id(sell)["shares"] == 7
    tick(world, cfg, "09:05")
    assert [i for i in world.broker.placed("buy") if ".20261123.1." in i] == [BUY1]
    assert any(d["reason"].startswith("partial_buy") for d in decisions(world, "alert"))


def test_a_fill_smaller_than_min_shares_still_gets_a_lot_and_a_sell(world):
    cfg = live_config()
    assert orders.arm_rule(cfg)["min_shares"] > 1
    part_filled(world, cfg, qty=1)
    tick(world, cfg, "09:03")
    tick(world, cfg, "09:04")
    assert [x["quantity"] for x in lots(world)] == [1]
    assert orders.parse_id(world.broker.placed("sell")[0])["shares"] == 1


def test_a_pending_cancel_is_not_asked_twice_and_is_asked_again_if_it_lapses(world):
    cfg = live_config()
    oid = part_filled(world, cfg)

    def taken(order_id):
        world.broker.calls.append(("cancel", world.broker.book[order_id]["external_identifier"]))
        world.broker.book[order_id]["status"] = "Cancel Requested"
        return {"ok": True, "order_id": order_id}

    world.broker.cancel = taken
    for hhmm in ("09:03", "09:04", "09:05"):
        tick(world, cfg, hhmm)
    assert world.broker.cancelled() == [BUY1] and decisions(world, "refused") == []
    world.broker.book[oid]["status"] = "Live"
    tick(world, cfg, "09:06")
    assert world.broker.cancelled() == [BUY1, BUY1]
    world.broker.fill(oid, 93.0)
    tick(world, cfg, "09:07")
    assert [x["quantity"] for x in lots(world)] == [10]


def test_a_gap_does_not_start_the_wait_again(world, tmp_path):
    cfg = live_config()
    part_filled(world, cfg)
    world.conn.close()
    world.conn = live_db.connect(str(tmp_path / "live_trades.db"))
    tick(world, cfg, "11:30")
    assert world.broker.cancelled() == [BUY1]


def test_unarmed_leaves_a_part_filled_buy_alone(world):
    cfg = live_config()
    part_filled(world, cfg)
    disarm()
    tick(world, cfg, "09:10")
    assert world.broker.cancelled() == []


def test_dry_run_only_journals_the_part_fill_cancel(world):
    part_filled(world, live_config())
    tick(world, live_config(dry_run=True), "09:03")
    assert world.broker.cancelled() == []
    assert any(d["reason"] == f"would cancel buy TQQQ {BUY1}" for d in decisions(world, "dry_run"))


def test_the_part_fill_rule_journals_its_boundary_once(world):
    tick(world, live_config(), "09:00")
    tick(world, live_config(), "09:01")
    sql = "SELECT break_date FROM measurement_breaks WHERE key = 'part_fill_cancel'"
    assert [r[0] for r in world.conn.execute(sql)] == [DAY]


# --------------------------------------------------------------------------- the symbols the arm covers
def _arm_for(symbols, *, persists: bool = True) -> None:
    stamp = ({"persists": True, "dry_run": False} if persists else {}) | (
        {} if symbols is None else {"symbols": symbols}
    )
    _live.write_arm_record("ladder", date=DAY, at="t", armed_by="test", stamp=stamp)


def _both(world, **over) -> dict:
    world.cache.summary("SOXL", DAY, prev_day_close=50.0)
    world.cache.quote("SOXL", 47.0, 47.1)
    wide = {"max_open_lots": 1, "max_open_lots_total": 4, "max_open_lots_per_group": 4}
    return two_fund_config(arm_persists=True, **{**wide, **over})


def _bought(world) -> set[str]:
    return {orders.parse_id(eid)["symbol"] for eid in world.broker.placed() if eid.startswith("ldr.b.")}


def test_a_ladder_switched_off_is_no_news_about_the_arm(world):
    _arm_for(["TQQQ"])
    tick(world, _both(world, ladders={"SOXL": {"enabled": False}}), "09:00")
    assert _bought(world) == {"TQQQ"} and decisions(world, "alert") == []
    assert [d["reason"] for d in decisions(world, "blocked") if d["symbol"] == "SOXL"] == ["ladder_off"]


@pytest.mark.parametrize("persists", [True, False])
def test_a_symbol_the_arm_does_not_cover_takes_no_buy(world, persists):
    _arm_for(["TQQQ"], persists=persists)
    tick(world, _both(world), "09:00")
    assert _bought(world) == {"TQQQ"}
    for mode in ("blocked", "alert"):
        assert [d["symbol"] for d in decisions(world, mode) if d["reason"] == "not_armed_symbol"] == ["SOXL"]


def test_a_symbol_the_arm_does_not_cover_loses_its_resting_buy_and_keeps_its_sell(world):
    cfg = _both(world)
    _arm_for(["TQQQ", "SOXL"])
    tick(world, cfg, "09:00")
    assert _bought(world) == {"TQQQ", "SOXL"}
    [buy] = [e for e in world.broker.placed() if e.startswith("ldr.b.SOXL")]
    [order_id] = [k for k, r in world.broker.book.items() if r["external_identifier"] == buy]
    world.broker.fill(order_id, 46.5)
    tick(world, cfg, "09:01")
    sells = [e for e in world.broker.placed() if e.startswith("ldr.s.session-SOXL")]
    assert len(sells) == 1
    _arm_for(["SOXL"])
    tick(world, cfg, "09:02")
    resting = {w["external_identifier"] for w in world.broker.working_orders()}
    assert not [e for e in resting if e.startswith("ldr.b.TQQQ")] and set(sells) <= resting


def test_a_record_with_no_list_covers_the_symbols_its_ledger_has_traded_and_is_left_alone(world):
    cfg = _both(world)
    _arm_for(["SOXL"])
    tick(world, cfg, "09:00")
    assert _bought(world) == {"SOXL"}
    _arm_for(None)
    before = _live.arm_record_path("ladder").read_bytes()
    tick(world, cfg, "09:01")
    assert _bought(world) == {"SOXL"}
    assert "ldr.b.SOXL" in " ".join(w["external_identifier"] for w in world.broker.working_orders())
    assert _live.arm_record_path("ladder").read_bytes() == before


def test_a_list_that_does_not_read_covers_nothing(world):
    _arm_for({"TQQQ": 1, "SOXL": 1})
    tick(world, _both(world), "09:00")
    assert _bought(world) == set()


def test_an_arm_that_ends_under_a_tick_stops_its_buys_and_is_no_news_about_a_symbol(world, monkeypatch):
    _arm_for(["TQQQ", "SOXL"])
    read = world.broker.positions

    def positions():
        disarm()
        return read()

    monkeypatch.setattr(world.broker, "positions", positions)
    tick(world, _both(world), "09:00")
    assert _bought(world) == set()
    assert not [d for d in decisions(world, "alert") if d["reason"] == "not_armed_symbol"]

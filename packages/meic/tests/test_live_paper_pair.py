"""The Alpaca paper pair's own tick, stages, stops, fees and check.

Every test runs the real command line, tick and adapter over a fake Alpaca (`AlpacaHarness`), so what
reached the broker is read from its requests and never from the loop's own account of itself."""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "core" / "tests"))
from broker_harness import AlpacaHarness
from cherrypick.core import alpaca
from cherrypick.core import killcriteria as kill
from cherrypick.core import livepositions as livepos
from test_live_account import mem_keyring, restore  # noqa: F401 -- fixtures
from test_live_pairs import SUITE
from test_live_scaffold import DAY, KILL, LC, LP, SC, SP, _config, _entry_snapshot

from cherrypick.meic import live_account, live_loop, paper, paper_pair, paths, stream_request

PAIR = "alpaca.paper"
OFFICIAL_CLOSE = live_loop.official_close
ET = ZoneInfo("America/New_York")
WINDOW = {"entry_window_start": "12:00", "entry_window_end": "13:00"}
ENTRY = {
    "enabled": True,
    "stage": "trial",
    "symbol": "XSP",
    "gate0_confirmed": "someone, a date",
    "daily_loss_halt_dollars": 200,
    "kill": {**KILL, "written": "2026-07-01"},  # before the test day, so its trades are scored
    **WINDOW,
}


class Pair:
    def __init__(self, home, monkeypatch):
        self.home, self.patch, self.api = home, monkeypatch, AlpacaHarness(monkeypatch)
        self.entry, self.top = dict(ENTRY), {"enable_live_trading": False}
        self.margin = {"enabled": False, "symbol": "XSP"}
        self.snap, self.close = _entry_snapshot(), (None, "none")
        self.at("12:30")

    def at(self, clock, day=DAY):
        now = datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=ET)
        self.patch.setattr(live_loop._pl, "_now_et", lambda: now)
        self.patch.setattr(paper, "_now_et", lambda: now)
        self.snap = {**self.snap, "date": day, "now_et": clock}

    def write(self):
        cfg = {**_config(), **self.top, "live_accounts": {PAIR: self.entry, "margin": self.margin}}
        (self.home / "config").mkdir(exist_ok=True)
        (self.home / "config" / "meic.json").write_text(json.dumps(cfg), encoding="utf-8")

    def run(self, *argv, login=PAIR):
        self.write()
        return live_loop.main([*argv, *(["--login", login] if login else [])])

    def tick(self, clock=None, **entry):
        self.entry.update(entry)
        if clock:
            self.at(clock)
        return self.run("--once", "--live")

    def json(self, capsys, *argv):
        capsys.readouterr()
        rc = self.run(*argv)
        return rc, json.loads(capsys.readouterr().out)

    def folder(self, stage="trial"):
        base = self.home / "data" / "meic" / PAIR
        return base if stage == "on" else base / stage

    def rows(self, stage="trial", table="ic_trades"):
        with sqlite3.connect(self.folder(stage) / "meic_trades.db") as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id")]

    def ticks(self, stage="trial"):
        return [json.loads(x) for x in (self.folder(stage) / "ticks.jsonl").read_text().splitlines()]

    @property
    def sent(self):
        return [(m, p, b) for m, p, _, b in self.api.requests if m != "GET"]

    def open_condor(self, stage="trial"):
        """One entry placed and filled."""
        self.tick("12:30", stage=stage)
        self.api.fill(self.api.submitted[-1], prices=(0.60, 0.20, 0.72, 0.05))
        self.tick("12:31")
        assert self.rows(stage)[-1]["status"] == "open"


@pytest.fixture
def pair(restore, mem_keyring, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setenv("MEIC_DATA_DIR", str(tmp_path / "data" / "meic"))
    (tmp_path / "config.json").write_text(json.dumps(SUITE), encoding="utf-8")
    mem_keyring[("cherrypick-alpaca", "production:account_number")] = AlpacaHarness.ACCOUNT
    p = Pair(tmp_path, monkeypatch)
    monkeypatch.setitem(alpaca.AlpacaBroker.__init__.__kwdefaults__, "get_session", lambda: p.api.client)
    monkeypatch.setattr(alpaca, "CANCEL_WAITS_SECONDS", ())
    monkeypatch.setattr(live_loop, "_build_snapshot", lambda cfg, symbol: (p.snap, None))
    monkeypatch.setattr(live_loop, "official_close", lambda broker, symbol: p.close)
    return p


# --------------------------------------------------------------------------- the arm and the other gates
def test_only_a_paper_pair_runs_unarmed(pair, capsys, monkeypatch):
    pair.tick()
    (method, path, order), *more = pair.sent
    assert (method, path, len(order["legs"]), more) == ("POST", "/v2/orders", 4, [])
    assert order["order_class"] == "mleg" and order["limit_price"].startswith("-")
    assert not (pair.home / "state" / "meic.alpaca.paper-live-arm.json").exists()

    for flag in (("--arm", "--confirm", "YES"), ("--install-task",), ("--disarm",)):
        rc, said = pair.json(capsys, *flag)
        assert rc == 1 and "not armed" in said["error"]

    # Main, the same minute, its gates all met but the arm: nothing.
    reached = []
    monkeypatch.setattr(live_loop, "_tick", lambda *a, **k: reached.append(a) or 0)
    monkeypatch.setattr(live_loop, "make_broker", lambda *a: reached.append(a))
    pair.top = {"enable_live_trading": True}
    assert pair.run("--once", "--live", login=None) == 0 and reached == []
    # A further tastytrade login the same: its entry is as complete, and it still waits for its arm.
    pair.margin = {**ENTRY, "dry_run": False}
    del pair.margin["stage"]
    assert pair.run("--once", "--live", login="margin") == 0 and reached == []


def _halt(p):
    flag = Path(live_loop.halt_flag_path())
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("stop")


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (_halt, "halt_flag_present"),
        (lambda p: p.entry.update(kill=None), "kill_criteria"),
        (lambda p: p.entry.update(max_structures_per_day=0), "max_structures_per_day_reached"),
        (lambda p: p.at("13:30"), "outside_entry_window"),
        (lambda p: p.entry.update(enabled=False), None),
        (lambda p: p.entry.update(disarm_time="12:15"), None),
        (lambda p: p.entry.update(gate0_confirmed=""), "gate0_confirmed"),
        (lambda p: p.entry.update(resting_stop={"enabled": True}), "resting_stop.enabled"),
    ],
)
def test_the_other_gates_still_hold(pair, change, says):
    change(pair)
    pair.tick()
    assert pair.sent == []
    if says:
        assert says in pair.ticks()[-1]["reason"]


def test_the_daily_loss_breaker_still_holds(pair):
    pair.open_condor()
    with sqlite3.connect(pair.folder() / "meic_trades.db") as con:
        con.execute("UPDATE ic_trades SET pnl = -500")
    pair.tick("12:32", max_structures_per_day=None)
    assert "daily_loss_breaker" in pair.ticks()[-1]["reason"] and len(pair.api.submitted) == 1


# --------------------------------------------------------------------------- stages
@pytest.mark.parametrize("stage", [None, "dry_run", "trial", "on"])
def test_each_stage_has_its_own_files(pair, stage):
    pair.entry.pop("stage")
    if stage:
        pair.entry["stage"] = stage
    pair.entry["start_date"] = DAY
    pair.tick()
    ran = stage or "dry_run"
    assert len(pair.sent) == (0 if ran == "dry_run" else 1)
    assert pair.ticks(ran)[-1]["entry"] == ("dry_run" if ran == "dry_run" else "placed")
    assert len(pair.rows(ran)) == len(pair.sent) and pair.rows(ran, "entry_attempts")
    written = {f.relative_to(pair.folder("on")).parts[0] for f in pair.folder("on").rglob("*") if f.is_file()}
    account = {"live_broker_health.json", "live_held.json", "live_once.lock"}
    own = {
        "meic_trades.db",
        "meic_trades.db-shm",
        "meic_trades.db-wal",
        "ticks.jsonl",
        "live_orphans.json",
        "entry_intents.json",
    }
    assert written - account <= (own if ran == "on" else {ran})


@pytest.mark.parametrize("bad", [{"stage": "live"}, {"stage": None}, {"dry_run": False}])
def test_a_stage_nobody_defined_refuses(pair, capsys, bad):
    pair.entry.update(bad)
    rc, said = pair.json(capsys, "--once", "--live")
    assert rc == 1 and "stage" in said["error"] and pair.api.requests == []


def test_a_dry_run_ledger_sends_nothing_whatever_the_loop_decides(pair, monkeypatch):
    monkeypatch.setattr(live_loop, "live_dry_run", lambda cfg: False)
    pair.tick(stage="dry_run")
    assert pair.sent == [] and "broker_rejected" in pair.ticks("dry_run")[-1]["reason"]


def test_on_starts_clean(pair):
    pair.open_condor("trial")
    pair.tick("12:32", stage="on")
    assert "start_date_missing" in pair.ticks("on")[-1]["reason"]
    pair.tick("12:33", start_date=DAY)
    assert "trial_not_flat" in pair.ticks("on")[-1]["reason"]
    pair.close = (590.0, "official")
    pair.tick("16:05")  # the trial condor settles
    assert pair.rows("trial")[0]["status"] == "expired"
    pair.tick("12:40", start_date="2026-07-09")
    assert pair.ticks("on")[-1]["reason"] == "before_start_date (2026-07-09)"
    assert len(pair.api.submitted) == 1
    pair.tick("12:41", start_date=DAY)
    assert len(pair.api.submitted) == 2 and pair.rows("on")[0]["status"] == "pending"


@pytest.mark.parametrize("change", [{"stage": "dry_run"}, {"stage": "on"}, {"enabled": False}])
def test_a_stage_change_strands_nothing(pair, change):
    pair.open_condor("trial")
    quotes = {SP: (3.9, 4.1), LP: (0.9, 1.1), SC: (0.05, 0.1), LC: (0.01, 0.05)}
    pair.snap = {**pair.snap, "leg_quotes": {s: {"bid": b, "ask": a} for s, (b, a) in quotes.items()}}
    pair.tick("12:35", **change)
    assert len(pair.sent) == 2 and len(pair.sent[-1][2]["legs"]) == 2  # the put side is closed
    assert len(pair.rows("trial")) == 1
    pair.api.fill(pair.api.submitted[-1], prices=(4.0, 1.0))
    pair.close = (590.0, "official")
    pair.tick("12:36")
    pair.tick("16:05")
    row = pair.rows("trial")[0]
    assert (row["status"], row["exit_reason"]) == ("stopped", "stopped+expired_settlement")
    before = len(pair.api.requests)
    if change.get("enabled") is False:
        pair.tick("16:06")
        assert len(pair.api.requests) == before  # flat and off: the tick asks nobody anything


def test_what_is_per_stage_and_what_is_per_account(pair):
    live_account.activate(PAIR)
    seen = {}
    for stage in paths.STAGES:
        live_account.use_stage(stage)
        db = str(paths.live_db_path())
        seen[stage] = (
            (
                db,
                live_loop._intents_path(db),
                paths.kill_key(),
                live_loop._criticals_path(),
                live_loop._orphans_path(),
            ),
            (
                live_loop._hold_path(),
                live_loop._once_lock_path(),
                paths.live_key(),
                stream_request.live_request_name(),
            ),
        )
    own, shared = zip(*seen.values(), strict=True)
    assert all(len(set(column)) == 3 for column in zip(*own, strict=True)) and len(set(shared)) == 1
    assert seen["on"][0][2] == "meic.alpaca.paper"

    # A condor held in `trial` is still quoted, still known and still published from another stage.
    pair.open_condor("trial")
    pair.tick("12:35", stage="dry_run")
    state = pair.home / "state"
    known = json.loads((state / "live_known_orders" / "meic.alpaca.paper.json").read_text())["order_ids"]
    legs = json.loads((state / "live_open_legs" / "meic.alpaca.paper.json").read_text())["legs"]
    assert known == pair.api.submitted and len(legs) == 4
    assert [s["db"] for s in stream_request.leg_sources(live=True)][:1] == [
        str(pair.folder("dry_run") / "meic_trades.db")
    ]
    assert len(stream_request.leg_sources(live=True)) == 2


def test_a_kill_in_trial_does_not_reach_on(pair):
    live_account.activate(PAIR)
    live_account.use_stage("trial")
    kill.latch(paths.kill_key(), "live", {"state": kill.BLOCKED, "reasons": ["x"]})
    assert kill.latched(paths.kill_key())
    live_account.use_stage("on")
    assert kill.latched(paths.kill_key()) is None


def test_neither_book_ever_refuses_the_other(pair):
    pair.open_condor("trial")
    spec = {"legs": [{"action": "buy to open", "symbol": "XSP   260708P00583000", "quantity": 1}]}
    assert livepos.cross_module_conflict("meic.alpaca.paper-2", "XSP", spec) is None
    for real in ("meic", "meic.margin", "flies", "bwb"):
        assert livepos.cross_module_conflict(real, "XSP", spec) is None
        livepos.publish_open_legs(
            real, [{"underlying": "XSP", "expiry": DAY, "right": "P", "strike": 583, "qty": 1}], now_iso="x"
        )
    short = {"legs": [{**spec["legs"][0], "action": "sell to open"}]}
    assert livepos.cross_module_conflict("meic.alpaca.paper", "XSP", short) is None


# --------------------------------------------------------------------------- closing a side
def test_the_loop_closes_a_side_itself(pair):
    pair.open_condor()
    quotes = {SP: (3.9, 4.1), LP: (0.9, 1.1), SC: (0.05, 0.1), LC: (0.01, 0.05)}
    pair.snap = {**pair.snap, "leg_quotes": {s: {"bid": b, "ask": a} for s, (b, a) in quotes.items()}}
    pair.tick("12:35")
    close = pair.sent[-1][2]
    assert [leg["position_intent"] for leg in close["legs"]] == ["buy_to_close", "sell_to_close"]
    assert all(len(order["legs"]) in (2, 4) for _, _, order in pair.sent)


def test_a_close_is_not_replaced_until_its_cancel_is_final(pair, monkeypatch):
    pair.open_condor()
    quotes = {SP: (3.9, 4.1), LP: (0.9, 1.1), SC: (0.05, 0.1), LC: (0.01, 0.05)}
    pair.snap = {**pair.snap, "leg_quotes": {s: {"bid": b, "ask": a} for s, (b, a) in quotes.items()}}
    pair.tick("12:35")
    taken = pair.api.kill
    monkeypatch.setattr(pair.api, "kill", lambda oid, how="canceled": taken(oid, "pending_cancel"))
    pair.tick("12:36")
    assert pair.api.cancelled and len(pair.api.submitted) == 2  # accepted, not final: no second close
    taken(pair.api.submitted[-1])
    pair.tick("12:37")
    assert len(pair.api.submitted) == 3


def test_no_tastytrade_companions(pair, capsys):
    pair.entry["use_order_alert_daemon"] = True
    pair.tick()
    rc, said = pair.json(capsys, "--install-task")
    assert rc == 1 and not list((pair.home / "state").glob("*-live-arm.json"))


def test_market_data_is_tastytrades(pair):
    pair.open_condor()
    pair.close = (None, "error: TimeoutError")
    pair.tick("16:05")
    row = pair.rows()[0]
    assert row["status"] == "open" and row["exit_time"] is None
    live_account.use_stage("trial")
    broker = live_loop.make_broker({"live": {}}, AlpacaHarness.ACCOUNT)
    from cherrypick.meic import session

    assert broker._market_data._get_session is session.get_session


def test_the_settlement_print_is_asked_of_main_s_login(pair, monkeypatch):
    from cherrypick.core import settlement

    from cherrypick.meic import session

    asked = []

    async def posted(sess, symbol):
        asked.append((sess, symbol))
        return 590.0, "official"

    pair.open_condor()
    monkeypatch.setattr(live_loop, "official_close", OFFICIAL_CLOSE)
    monkeypatch.setattr(session, "get_session", lambda: "main's session")
    monkeypatch.setattr(settlement, "official_index_close", posted)
    monkeypatch.setattr(settlement, "is_official_source", lambda source: source == "official")
    pair.tick("16:05")
    assert asked == [("main's session", "XSP")] and pair.rows()[0]["status"] == "expired"


def test_a_stage_moved_back_waits_for_the_later_one(pair):
    pair.entry["start_date"] = DAY
    pair.open_condor("on")
    pair.tick("12:35", stage="trial")
    assert "on_not_flat" in pair.ticks("trial")[-1]["reason"] and len(pair.api.submitted) == 1


def test_a_session_left_open_is_settled_by_the_pair_s_own_job(pair, monkeypatch):
    pair.open_condor()
    monkeypatch.setattr("cherrypick.core.settlement.dated_index_close", lambda symbol, session: 590.0)
    pair.at("09:31", day="2026-07-09")
    pair.tick()
    row = pair.rows()[0]
    assert (row["status"], row["trade_date"], row["fees_source"]) == ("expired", DAY, "modeled_alpaca")


def test_an_entry_that_died_overnight_does_not_block_for_good(pair):
    pair.tick()
    pair.api.kill(pair.api.submitted[0], "expired")
    pair.at("12:30", day="2026-07-09")
    pair.tick()
    assert [r["status"] for r in pair.rows()] == ["cancelled", "pending"]


# --------------------------------------------------------------------------- stopping for a person
def _part_fill(pair, how="canceled"):
    order = pair.api.orders[pair.api.submitted[-1]]
    leg = order["legs"][0]
    leg.update(filled_qty=leg["qty"], filled_avg_price="0.60")
    order["status"] = how


def test_a_partial_fill_stops_the_pair(pair, capsys):
    pair.tick()
    _part_fill(pair)
    pair.tick("12:31", max_structures_per_day=None)
    pair.tick("12:32")
    pair.close = (590.0, "official")
    pair.tick("16:05")
    assert len(pair.sent) == 1  # nothing after the entry itself, a cancel included
    oid = pair.rows()[0]["ic_order_id"]
    criticals = (pair.folder() / "live_criticals.jsonl").read_text().splitlines()
    assert len([c for c in criticals if "filled in part" in c]) == 1
    assert f"partial_fill ({oid})" in pair.ticks()[-1]["reason"]
    assert list(pair.json(capsys, "--status")[1]["stopped"]) == [oid]

    assert "--pnl" in pair.json(capsys, "--acknowledge", oid)[1]["error"]
    pair.api.hold_position("XSP260708P00583000", -1)
    assert "still lists" in pair.json(capsys, "--acknowledge", oid, "--pnl", "-20")[1]["error"]
    pair.api.held.clear()
    assert pair.json(capsys, "--acknowledge", oid, "--pnl", "-20")[0] == 0
    pair.tick("12:40")
    row = pair.rows()[0]
    assert (row["status"], row["exit_reason"], row["pnl"]) == ("stopped", "partial_fill", -20)
    assert row["fees_source"] == "modeled_alpaca" and len(pair.api.submitted) == 2


def test_a_partly_filled_close_is_left_alone(pair):
    pair.open_condor()
    quotes = {SP: (3.9, 4.1), LP: (0.9, 1.1), SC: (0.05, 0.1), LC: (0.01, 0.05)}
    pair.snap = {**pair.snap, "leg_quotes": {s: {"bid": b, "ask": a} for s, (b, a) in quotes.items()}}
    pair.tick("12:35")
    _part_fill(pair)
    pair.close = (590.0, "official")
    for clock in ("12:36", "12:37", "16:05"):
        pair.tick(clock)
    assert len(pair.sent) == 2 and pair.rows()[0]["exit_time"] is None


PUT_STOP = {SP: (3.9, 4.1), LP: (0.9, 1.1), SC: (0.05, 0.1), LC: (0.01, 0.05)}


def _quotes(pair, quotes):
    pair.snap = {**pair.snap, "leg_quotes": {s: {"bid": b, "ask": a} for s, (b, a) in quotes.items()}}


def test_no_entry_in_the_tick_that_finds_the_partial_fill(pair):
    """Found while managing the stage left behind, before the stage in force decides on its entry."""
    pair.entry["start_date"] = DAY
    pair.open_condor("on")
    calm = pair.snap
    _quotes(pair, PUT_STOP)
    pair.tick("12:35")
    _part_fill(pair)
    pair.snap = calm
    pair.tick("12:36", stage="trial")
    assert len(pair.api.submitted) == 2 and "partial_fill" in pair.ticks("trial")[-1]["reason"]


def test_an_acknowledged_close_stays_acknowledged(pair, capsys):
    pair.open_condor()
    _quotes(pair, PUT_STOP)
    pair.tick("12:35")
    _part_fill(pair)
    pair.tick("12:36")
    oid = pair.rows()[0]["ic_order_id"]
    assert pair.json(capsys, "--acknowledge", oid, "--pnl", "-250")[0] == 0
    pair.tick("12:37")
    assert pair.json(capsys, "--status")[1]["stopped"] == {}
    row = pair.rows()[0]
    assert (row["status"], row["pnl"], row["fees_source"]) == ("stopped", -250, "modeled_alpaca")


def test_a_condor_with_a_working_close_is_not_flat(pair, capsys):
    pair.open_condor()
    _quotes(pair, {**PUT_STOP, SC: (3.9, 4.1), LC: (0.9, 1.1)})
    pair.tick("12:35")
    assert len(pair.api.submitted) == 3
    order = pair.api.orders[pair.api.submitted[1]]
    order["legs"][0].update(filled_qty="1", filled_avg_price="4.0")
    order["status"] = "canceled"
    taken = pair.api.kill
    pair.api.kill = lambda oid, how="canceled": taken(oid, "pending_cancel")
    pair.tick("12:36")
    oid = pair.rows()[0]["ic_order_id"]
    said = pair.json(capsys, "--acknowledge", oid, "--pnl", "-250")[1]
    assert "still working" in said["error"]


def test_an_entry_whose_row_will_not_save_halts_this_pair_alone(pair, monkeypatch):
    saved = paper._save_trade
    monkeypatch.setattr(paper, "_save_trade", lambda row, db: {"ok": False, "error": "disk"})
    pair.tick(max_structures_per_day=None)
    pair.tick("12:31")
    assert len(pair.api.submitted) == 1 and "does not save" in pair.ticks()[-1]["reason"]
    assert not Path(live_loop.halt_flag_path()).exists()
    monkeypatch.setattr(paper, "_save_trade", saved)
    pair.tick("12:32", max_structures_per_day=1)
    assert len(pair.rows()) == 1 and len(pair.api.submitted) == 1


# --------------------------------------------------------------------------- fees
def test_the_schedule_fee_is_recorded(pair):
    pair.open_condor()
    pair.close = (590.0, "official")
    pair.tick("16:05")
    row = pair.rows()[0]
    # Four XSP contracts: $2.00 commission, 6c ORF, 10c OCC, and CAT and SEC a cent each once rounded up.
    # XSP has no exchange fee under ten contracts.
    assert (row["fees"], row["fees_source"], row["settlement_fees"]) == (2.18, "modeled_alpaca", None)
    cfg = live_account.config_view(json.loads((pair.home / "config" / "meic.json").read_text()), PAIR)
    assert live_loop.kill_verdict(cfg, str(paths.live_db_path()))["state"] == kill.NORMAL


def test_a_fee_that_cannot_be_read_is_none_and_blocks(pair, monkeypatch):
    pair.open_condor()
    pair.close = (590.0, "official")
    pair.api.orders[pair.api.submitted[0]]["legs"][0]["filled_qty"] = "0"
    pair.tick("16:05")
    row = pair.rows()[0]
    assert (row["status"], row["fees"], row["fees_source"]) == ("expired", None, None)
    pair.tick("12:40", max_structures_per_day=None)
    assert "have no net" in pair.ticks()[-1]["reason"] and len(pair.api.submitted) == 1


def test_a_changed_rate_comes_from_the_suite_config(pair):
    suite = {**SUITE, "broker": {**SUITE["broker"], "alpaca_fees": {"index_commission_per_contract": 0.0}}}
    (pair.home / "config.json").write_text(json.dumps(suite), encoding="utf-8")
    pair.open_condor()
    pair.close = (590.0, "official")
    pair.tick("16:05")
    assert pair.rows()[0]["fees"] == 0.18


# --------------------------------------------------------------------------- status and check
def test_status_names_the_account_and_its_stage(pair, capsys):
    said = pair.json(capsys, "--status")[1]
    assert {k: said[k] for k in ("account_name", "stage", "arm_exempt")} == {
        "account_name": PAIR,
        "stage": "trial",
        "arm_exempt": True,
    }
    assert "not applied" in said["deploy_limit"] and said["unmet_gates"] == []


def _session(pair, stage, *, until="13:01", act=None):
    pair.entry.update(stage=stage, start_date=DAY)
    first, last = (int(x[:2]) * 60 + int(x[3:]) for x in ("12:00", until))
    for m in range(first, last + 1, 4):
        pair.tick(f"{m // 60}:{m % 60:02d}")
        if act:
            act(m)
    pair.at("16:10")


def _names(pair, capsys):
    rc, said = pair.json(capsys, "--check")
    assert rc == 0 and said["ok"]
    return [f["name"] for f in said["fails"]], said


def test_check_with_no_session(pair, capsys):
    assert _names(pair, capsys)[0] == ["no_session"]


def test_check_a_dry_run(pair, capsys):
    _session(pair, "dry_run")
    names, said = _names(pair, capsys)
    assert names == [] and said["pass"] is True and said["session"] == DAY
    pair.at("12:45")
    assert _names(pair, capsys)[0] == ["window_not_over"]


def test_check_a_dry_run_that_stopped_half_way(pair, capsys):
    _session(pair, "dry_run", until="12:30")
    assert _names(pair, capsys)[0] == ["window_not_covered"]


def test_check_sees_an_order_the_ledger_does_not_know(pair, capsys):
    pair.api._submit({"qty": "1", "client_order_id": "meic-stray", "type": "limit", "limit_price": "1"})
    _session(pair, "dry_run")
    assert "unrecorded_order" in _names(pair, capsys)[0]


def _hold_the_condor(pair):
    for sym, qty in (("P00583000", -1), ("P00578000", 1), ("C00598000", -1), ("C00603000", 1)):
        pair.api.hold_position(f"XSP260708{sym}", qty)


@pytest.mark.parametrize("stage", ["trial", "on"])
def test_check_a_session_that_filled(pair, capsys, stage):
    def act(minute):
        if minute == 12 * 60:
            pair.api.fill(pair.api.submitted[0], prices=(0.60, 0.20, 0.72, 0.05))
            _hold_the_condor(pair)

    _session(pair, stage, act=act)
    assert "still_held" in _names(pair, capsys)[0]
    pair.close = (590.0, "official")
    pair.tick("16:05")
    pair.at("16:10")
    names, said = _names(pair, capsys)
    assert names == [], said["fails"]


def test_check_names_a_rejection(pair, capsys):
    pair.api.submit_answer = (422, {"code": 42210000, "message": "index options are not enabled"})
    _session(pair, "trial")
    names, said = _names(pair, capsys)
    assert names == ["rejected"] and "not enabled" in str(said["fails"][0]["detail"])


def test_check_names_a_no_fill(pair, capsys):
    pair.entry["max_structures_per_day"] = 1
    killed = []

    def act(minute):
        if minute == 13 * 60 and not killed:
            killed.append(1)
            pair.api.kill(pair.api.submitted[-1], "expired")

    _session(pair, "trial", act=act)
    pair.tick("13:02")
    pair.at("16:10")
    assert _names(pair, capsys)[0] == ["no_fill"]


def test_check_names_positions_that_differ(pair, capsys):
    def act(minute):
        if minute == 12 * 60:
            pair.api.fill(pair.api.submitted[0], prices=(0.60, 0.20, 0.72, 0.05))

    _session(pair, "trial", act=act)
    assert "positions_differ" in _names(pair, capsys)[0]


def test_the_ladder_s_shares_and_orders_are_not_meic_s(pair, capsys):
    """The ladder's paper pair trades shares in the same account."""

    def act(minute):
        if minute == 12 * 60:
            pair.api.fill(pair.api.submitted[0], prices=(0.60, 0.20, 0.72, 0.05))
            _hold_the_condor(pair)

    for symbol in ("XSP", "TQQQ"):
        pair.api.held.append({"symbol": symbol, "qty": "3", "side": "long", "asset_class": "us_equity"})
    pair.api.orders["ladder"] = {
        "id": "ladder", "client_order_id": "ldr.b.TQQQ.20260708.1.3x9300.t", "status": "new", "symbol": "TQQQ",
        "order_class": "", "side": "buy", "qty": "3", "filled_qty": "0", "limit_price": "93",
        "filled_avg_price": None, "legs": None,
    }  # fmt: skip
    _session(pair, "trial", act=act)
    pair.close = (590.0, "official")
    pair.tick("16:05")
    pair.at("16:10")
    assert _names(pair, capsys)[0] == []
    assert pair.api.orders["ladder"]["status"] == "new"


def test_check_refuses_a_debit_taken_for_a_credit(pair, capsys):
    """The order's own price has no sign; only the legs show which way the money went."""

    def act(minute):
        if minute == 12 * 60:
            pair.api.fill(pair.api.submitted[0], prices=(0.20, 0.60, 0.05, 0.72))
            _hold_the_condor(pair)

    _session(pair, "trial", act=act)
    assert "credit_not_shown" in _names(pair, capsys)[0]


def test_check_is_a_paper_pair_s(pair, capsys):
    capsys.readouterr()
    assert pair.run("--check", login=None) == 1


def test_paper_pair_note_is_written_once(pair):
    live_account.activate(PAIR)
    live_account.use_stage("trial")
    said = []
    for _ in range(3):
        paper_pair.note_partial({"ic_order_id": "A"}, "entry", {}, said.append)
    assert len(said) == 1

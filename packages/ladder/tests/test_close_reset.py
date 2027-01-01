"""The `close_reset` entry rule (paper only): its levels are `session`'s steps from the latest regular
close, latched at the first tick at or after the close and held until the next one, and its count of
levels runs from that close to the next."""

import json
import pathlib

from conftest import at

from cherrypick.ladder import armwords, db, paper_loop, rules
from cherrypick.ladder import day as ladder_day

THU = "2026-11-12"
FRI = "2026-11-13"
MON = "2026-11-16"
SAT = "2026-11-14"
HALF = "2026-11-27"  # the day after Thanksgiving: an early close, 13:00
WED = "2026-11-25"
MON_AFTER = "2026-11-30"
EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "config.example.json"


def _arm(config, **more):
    return {**config, "arms": {"close-reset": {"entry": "close_reset", "target": "fixed"}, **more}}


def _tick(config, ledger, cache, day, hhmm):
    return paper_loop.run_once(config, ledger, cache_path=cache.path, when=at(day, hhmm))


def _window(ledger, cache, day, hhmm, symbol="TQQQ"):
    return paper_loop.close_window(ledger, cache.path, symbol, at(day, hhmm))


def _lots(ledger, arm="close-reset"):
    return [
        dict(r) for r in ledger.execute("SELECT * FROM ladder_positions WHERE arm = ? ORDER BY id", (arm,))
    ]


# --------------------------------------------------------------------------- the rule
def test_close_reset_prices_sessions_steps_from_its_reference():
    assert "close_reset" in rules.ENTRY_RULES
    assert rules.buy_level("close_reset", ref_close=100.0, last_buy=None) == 93.0
    assert rules.buy_level("close_reset", ref_close=100.0, last_buy=None, bought_today=2) == 80.43
    assert rules.buy_level("close_reset", ref_close=None, last_buy=None) is None


# --------------------------------------------------------------------------- the reference and its window
def test_before_the_close_the_window_is_the_previous_sessions_close(ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0).summary("TQQQ", FRI, day_close=90.0)
    assert _window(ledger, cache, FRI, "15:59") == (100.0, THU)


def test_at_the_close_the_days_own_close_is_latched_and_held(ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0).summary("TQQQ", FRI, day_close=90.0)
    assert _window(ledger, cache, FRI, "16:00") == (90.0, FRI)
    cache.summary("TQQQ", FRI, day_close=91.0)  # an after-hours print moves the running figure
    assert _window(ledger, cache, FRI, "17:00") == (90.0, FRI)
    assert _window(ledger, cache, MON, "10:00") == (90.0, FRI)


def test_an_unposted_close_keeps_the_old_window_until_it_posts(ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0)
    assert _window(ledger, cache, FRI, "16:05") == (100.0, THU)
    cache.summary("TQQQ", FRI, day_close=90.0)
    assert _window(ledger, cache, FRI, "16:06") == (90.0, FRI)


def test_a_weekend_and_a_holiday_carry_the_last_close(ledger, cache):
    cache.summary("TQQQ", FRI, day_close=90.0)
    assert _window(ledger, cache, SAT, "10:00") == (90.0, FRI)
    assert _window(ledger, cache, MON, "08:15") == (90.0, FRI)
    cache.summary("TQQQ", WED, day_close=80.0)
    assert _window(ledger, cache, "2026-11-26", "10:00") == (80.0, WED)  # Thanksgiving


def test_a_half_days_close_is_latched_at_one(ledger, cache):
    cache.summary("TQQQ", WED, day_close=80.0).summary("TQQQ", HALF, day_close=82.0)
    assert _window(ledger, cache, HALF, "12:59") == (80.0, WED)
    assert _window(ledger, cache, HALF, "13:00") == (82.0, HALF)


def test_no_posted_close_is_no_reference_and_prev_close_is_never_read(ledger, cache):
    cache.summary("TQQQ", FRI, prev_day_close=100.0).summary("TQQQ", MON, prev_day_close=95.0)
    assert _window(ledger, cache, MON, "10:00") == (None, None)


def test_a_latched_close_is_compared_with_the_posted_one_on_a_later_session(ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0).summary("TQQQ", FRI, day_close=90.0)
    _window(ledger, cache, FRI, "16:00")
    cache.summary("TQQQ", FRI, day_close=90.4)  # the posted close settles after the latch
    _window(ledger, cache, MON, "08:15")
    row = dict(ledger.execute("SELECT * FROM ladder_close_latches WHERE session = ?", (FRI,)).fetchone())
    assert (row["close"], row["posted_close"]) == (90.0, 90.4)


# --------------------------------------------------------------------------- the window in the tick
def test_level_one_buys_again_after_the_close_from_the_new_close(config, ledger, cache):
    cfg = _arm(config)
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache, FRI, "10:00")
    cache.quote("TQQQ", 96.80, 96.85)  # level 1 sells at its target, 96.72
    _tick(cfg, ledger, cache, FRI, "11:00")
    cache.summary("TQQQ", FRI, day_close=95.0).quote("TQQQ", 88.30, 88.35)
    _tick(cfg, ledger, cache, FRI, "16:00")
    lots = _lots(ledger)
    assert [lot["buy_level"] for lot in lots] == [93.0, 88.35]  # 95.00 x 0.93
    assert [lot["ref_close"] for lot in lots] == [100.0, 95.0]
    assert [lot["position_id"] for lot in lots] == [f"close-reset:TQQQ:{THU}:1", f"close-reset:TQQQ:{FRI}:1"]
    assert [lot["buy_session"] for lot in lots] == [FRI, FRI]
    (bought,) = ledger.execute("SELECT detail FROM ladder_decisions WHERE reason = 'bought'").fetchall()
    assert json.loads(bought[0])["ref"] == 100.0  # the journal folds a session's buys: the first stands


def test_an_evening_lot_and_the_next_mornings_are_steps_of_one_window(config, ledger, cache):
    cfg = _arm(config)
    cache.summary("TQQQ", FRI, day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache, FRI, "17:00")
    cache.quote("TQQQ", 86.40, 86.45)
    _tick(cfg, ledger, cache, MON, "10:00")
    lots = _lots(ledger)
    assert [lot["buy_level"] for lot in lots] == [93.0, 86.49]  # 0.93^2 of Friday's close
    assert [lot["buy_session"] for lot in lots] == [FRI, MON]
    assert [lot["position_id"] for lot in lots] == [f"close-reset:TQQQ:{FRI}:1", f"close-reset:TQQQ:{FRI}:2"]


def test_an_unposted_close_keeps_the_count_until_it_posts(config, ledger, cache):
    cfg = _arm(config)
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache, FRI, "10:00")
    cache.quote("TQQQ", 96.80, 96.85)
    _tick(cfg, ledger, cache, FRI, "11:00")  # level 1 sells
    cache.quote("TQQQ", 92.98, 93.00)
    _tick(cfg, ledger, cache, FRI, "16:05")  # Friday's close not posted: still Thursday's window
    assert [lot["buy_level"] for lot in _lots(ledger)] == [93.0]
    cache.summary("TQQQ", FRI, day_close=100.0)
    _tick(cfg, ledger, cache, FRI, "16:06")
    assert [lot["buy_level"] for lot in _lots(ledger)] == [93.0, 93.0]


def test_no_reference_records_no_reference_close(config, ledger, cache):
    cache.quote("TQQQ", 92.98, 93.00)
    _tick(_arm(config), ledger, cache, FRI, "10:00")
    reasons = {r[0] for r in ledger.execute("SELECT reason FROM ladder_decisions WHERE arm = 'close-reset'")}
    assert reasons == {"no_reference_close"}


def test_the_other_arms_keep_their_reference_count_and_ids(config, ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0).summary("TQQQ", FRI, day_close=95.0, prev_day_close=100.0)
    cache.quote("TQQQ", 92.98, 93.00)
    _tick(_arm(config, session={"entry": "session", "target": "fixed"}), ledger, cache, FRI, "16:00")
    (session_lot,) = _lots(ledger, "session")
    assert (session_lot["buy_level"], session_lot["ref_close"]) == (93.0, 100.0)
    assert session_lot["position_id"] == f"session:TQQQ:{FRI}:1"
    (snap,) = ledger.execute("SELECT ref_close FROM ladder_snapshots WHERE kind = 'tick'").fetchall()
    assert snap[0] == 100.0


def test_a_half_day_takes_no_lot_and_the_next_session_prices_from_its_close(config, ledger, cache):
    cfg = _arm(config)
    cache.summary("TQQQ", WED, day_close=100.0).summary("TQQQ", HALF, day_close=90.0)
    cache.quote("TQQQ", 83.00, 83.02)
    _tick(cfg, ledger, cache, HALF, "13:30")
    assert _lots(ledger) == []
    assert ledger.execute(
        "SELECT 1 FROM ladder_decisions WHERE arm = 'close-reset' AND reason = 'half_day_no_entries'"
    ).fetchone()
    _tick(cfg, ledger, cache, MON_AFTER, "09:00")
    assert [lot["buy_level"] for lot in _lots(ledger)] == [83.7]  # 90.00 x 0.93


# --------------------------------------------------------------------------- status, day view, journal
def test_status_reads_the_arms_own_reference_on_a_weekend(config, ledger, cache, monkeypatch):
    cache.summary("TQQQ", FRI, day_close=90.0).summary("TQQQ", MON, prev_day_close=99.0)
    monkeypatch.setattr(paper_loop, "now_et", lambda: at(SAT, "10:00"))
    out = paper_loop.run_status(_arm(config), ledger, cache_path=cache.path)
    assert out["funds"]["TQQQ"]["next_buy"]["close-reset"] == 83.7


def test_the_day_view_words_a_later_step_and_rests_the_windows_next_level(config, ledger, cache, monkeypatch):
    cfg = _arm(config)
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 86.40, 86.45)
    _tick(cfg, ledger, cache, FRI, "10:00")  # a gap through two levels
    monkeypatch.setattr(ladder_day, "_et", _FakeEt(at(FRI, "18:00")))
    out = ladder_day.paper_day(cfg, ledger, FRI)
    bases = sorted(
        (lot["basis"], lot["step"]) for f in out["fills"] if f["side"] == "buy" for lot in f["lots"]
    )
    assert bases == [("prev_close", None), ("session_step", 2)]
    (row,) = [r for r in out["next_buys"]["TQQQ"] if "close-reset" in r["arms"]]
    assert row["price"] == 80.43 and (row["basis"], row["step"]) == ("session_step", 3)


def test_the_arm_journals_one_arms_break_the_first_session_it_ticks(config, ledger, cache):
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 99.0, 99.02)
    _tick(config, ledger, cache, FRI, "10:00")
    assert db.measurement_breaks(ledger) == []
    cfg = {**config, "arms": {**config["arms"], "close-reset": {"entry": "close_reset", "target": "fixed"}}}
    _tick(cfg, ledger, cache, FRI, "10:01")
    _tick(cfg, ledger, cache, MON, "10:00")
    (row,) = db.measurement_breaks(ledger)
    assert (row["break_date"], row["key"]) == (FRI, "arms")
    assert row["old_value"] == "chain, once, decay, session"
    assert row["new_value"] == "chain, once, decay, session, close-reset"
    assert "close_reset" in row["note"]


def test_the_example_ships_the_arm_off_and_words_it():
    cfg = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    arm = cfg["arms"]["close-reset"]
    assert (arm["entry"], arm["target"], arm["enabled"]) == ("close_reset", "fixed", False)
    assert cfg["live"]["arm"] == "session"
    assert "close-reset" not in paper_loop.arms(cfg)
    words = json.dumps(armwords.settings(cfg))
    assert "close-reset" in words and "not enabled" in words


class _FakeEt:
    """day.py's clock seam: `now_et` and `today_iso` at a fixed instant, the rest from the real one."""

    def __init__(self, when):
        from cherrypick.ladder import day as d

        self._real, self._when = d._et, when

    def now_et(self):
        return self._when

    def today_iso(self):
        return self._when.date().isoformat()

    def __getattr__(self, name):
        return getattr(self._real, name)


# --------------------------------------------------------------------------- the close's own trail
def test_each_tick_records_the_sessions_day_close_as_the_cache_holds_it(config, ledger, cache):
    """#2157: the snapshot keeps the session's running `day_close` beside the quote, so a few
    sessions show when the close settles. Recorded whatever the arms, `close_reset` or not."""
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 99.0, 99.1)
    _tick(config, ledger, cache, FRI, "15:59")
    cache.summary("TQQQ", FRI, day_close=95.2)
    _tick(config, ledger, cache, FRI, "16:01")
    cache.summary("TQQQ", FRI, day_close=95.0)
    _tick(config, ledger, cache, FRI, "19:30")
    rows = ledger.execute("SELECT ts, day_close FROM ladder_snapshots ORDER BY id").fetchall()
    assert [r["day_close"] for r in rows] == [None, 95.2, 95.0]


def test_each_tick_records_the_closes_type_beside_it(config, ledger, cache):
    """#2157: the feed's type for that close (REGULAR while running, FINAL once official)."""
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 99.0, 99.1)
    cache.summary("TQQQ", FRI, day_close=95.2)
    cache.conn.execute("UPDATE stream_summary SET day_close_type = 'REGULAR' WHERE trade_date = ?", (FRI,))
    cache.conn.commit()
    _tick(config, ledger, cache, FRI, "16:01")
    cache.conn.execute("UPDATE stream_summary SET day_close_type = 'FINAL' WHERE trade_date = ?", (FRI,))
    cache.conn.commit()
    _tick(config, ledger, cache, FRI, "16:05")
    rows = ledger.execute("SELECT day_close_type FROM ladder_snapshots ORDER BY id").fetchall()
    assert [r["day_close_type"] for r in rows] == ["REGULAR", "FINAL"]


def test_its_steps_take_the_funds_own_drop_and_gain(config, ledger, cache):
    cfg = _arm(config)
    cfg["arms"]["close-reset"]["levels"] = {"TQQQ": {"drop": 0.04, "gain": 0.02}}
    cache.summary("TQQQ", THU, day_close=100.0).quote("TQQQ", 92.10, 92.12)
    _tick(cfg, ledger, cache, FRI, "10:00")
    assert [(lot["buy_level"], lot["target_price"]) for lot in _lots(ledger)] == [
        (96.0, 93.97),
        (92.16, 93.97),
    ]

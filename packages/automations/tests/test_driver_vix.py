"""VIX in a backtest where the store holds no reading (the full set's same-day stores hold none): the
previous session's close, flagged, so a level gate reads the last level known before the session and a
change gate reads nothing; never the session's own close, which is not known inside it."""

from __future__ import annotations

import copy
from types import SimpleNamespace

from cachebuilder import sessions_before
from market import CALENDAR
from market import rows as market_rows
from storebuilder import StoreBuilder
from test_driver import CLOSES
from test_paper_loop import DAY, ZERO_DTE_YEARS, world

from cherrypick.automations import arms, driver, gates, history

PRIOR = 15.5
VIX_DAILY = {sessions_before(DAY, 1)[0]: PRIOR, DAY: 40.0}  # the session's own close is never read


def store(tmp_path, *, vix):
    sb = StoreBuilder(tmp_path / f"store-{vix}.db")
    for d, c in zip(sessions_before(DAY, len(CLOSES)), CLOSES, strict=True):
        sb.close("SPX", d, c)
    rows = market_rows(6000.0, ZERO_DTE_YEARS, 0.2)
    for m in range(570, 611):
        sb.minute("SPX", DAY, m, DAY, 6000.0, rows, vix=vix)
    sb.close("SPX", DAY, 6003.0)
    return history.StoreHistory(tmp_path / f"store-{vix}.db", "SPX")


def gated(lo, hi):
    arm = copy.deepcopy(arms.load_arms()["iron-fly-1000"])
    arm["gates"] = [{"gate": "vix_level", "min": lo, "max": hi}]
    return arm


def snap(tmp_path, vix):
    return driver.snapshot_at([gated(10, 20)], store(tmp_path, vix=vix), DAY, 600, driver.Book(),
                              events=CALENDAR, vix_daily=VIX_DAILY)  # fmt: skip


def test_a_store_without_a_reading_gives_the_previous_close_flagged(tmp_path):
    s = snap(tmp_path, None)
    assert s.vix == PRIOR and s.vix_prev_close == PRIOR and s.vix_from_prior_close is True
    ctx = SimpleNamespace(snap=s)
    assert gates.vix_level(ctx, min=10, max=20) == (True, PRIOR)
    assert gates.vix_change_pct(ctx, min=-50, max=50) == (False, None)


def test_a_store_reading_is_taken_as_it_is(tmp_path):
    s = snap(tmp_path, 16.0)
    assert s.vix == 16.0 and s.vix_prev_close == PRIOR and s.vix_from_prior_close is False
    ok, change = gates.vix_change_pct(SimpleNamespace(snap=s), min=-50, max=50)
    assert ok and round(change, 6) == round((16.0 / PRIOR - 1) * 100, 6)


def test_a_vix_gate_lets_a_backtest_enter_on_a_store_without_readings(tmp_path):
    w = world(tmp_path)
    run = dict(events=CALENDAR, vix_daily=VIX_DAILY, costs=w.config)
    h = store(tmp_path, vix=None)
    book = driver.run({"iron-fly-1000": gated(10, 20)}, h, [DAY], **run)
    assert book.why["iron-fly-1000"] == {"entered": 1}
    shut = driver.run({"iron-fly-1000": gated(20, 30)}, h, [DAY], **run)
    assert "entered" not in shut.why["iron-fly-1000"]


def test_a_minute_missing_inside_a_session_the_store_reads_stays_without_one(tmp_path):
    """A recorder day whose readings start after 10:00 (a gap is carried forward from the last reading,
    so only a minute before the first has none): at 10:00 there is no VIX, as live, not the previous
    close."""
    sb = StoreBuilder(tmp_path / "gap.db")
    for d, c in zip(sessions_before(DAY, len(CLOSES)), CLOSES, strict=True):
        sb.close("SPX", d, c)
    rows = market_rows(6000.0, ZERO_DTE_YEARS, 0.2)
    for m in range(570, 611):
        sb.minute("SPX", DAY, m, DAY, 6000.0, rows, vix=None if m <= 600 else 16.0)
    sb.close("SPX", DAY, 6003.0)
    h = history.StoreHistory(tmp_path / "gap.db", "SPX")
    s = driver.snapshot_at([gated(10, 20)], h, DAY, 600, driver.Book(), events=CALENDAR, vix_daily=VIX_DAILY)
    assert s.vix is None and s.vix_from_prior_close is False


def test_the_intraday_history_never_reads_the_sessions_own_close():
    h = history.IntradayChainHistory("GLD", [], daily=[{"session": DAY, "close": 180.0}])
    assert h.vix_at(DAY, 600) is None

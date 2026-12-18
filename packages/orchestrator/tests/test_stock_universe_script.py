"""The stock-universe builder's rule, exercised on synthetic measurements.

`scripts/build_stock_universe.py` decides which names the market report's breadth engines run over,
and the only thing that makes a name belong is a measured tight market. So the value here is in
failing: each test breaks one part of that (a wide option, a stale quote, too few sessions, a low
rating) and asserts the name does not get in for exactly that reason.

It lives here beside the vendor collector's tests because the orchestrator schedules it; both could move
to the technicals package, which already holds the market report's engines.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "build_stock_universe.py"
ET = ZoneInfo("America/New_York")


def _module():
    spec = importlib.util.spec_from_file_location("build_stock_universe", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bsu = _module()

# Three fixed sessions, measured at 11:00 ET: permanent dates, nothing in them to expire.
DAYS = ("2026-09-21", "2026-09-22", "2026-09-23")
LATER = ("2026-09-24", "2026-09-25", "2026-09-28")
MONTHLY = "2026-10-16"  # October 2026's third Friday
WEEKLY = "2026-10-30"


def _at(day: str, hhmm: str = "11:00") -> datetime:
    hh, mm = (int(x) for x in hhmm.split(":"))
    return datetime.fromisoformat(day).replace(hour=hh, minute=mm, tzinfo=ET).astimezone(UTC)


def _quote(bid, ask, at: datetime, age_min: int = 1) -> dict:
    return {"bid": bid, "ask": ask, "updated_at": (at - timedelta(minutes=age_min)).isoformat()}


def _row(
    at: datetime,
    *,
    stock=(99.99, 100.01),
    call=(2.00, 2.04),
    put=(1.98, 2.02),
    rating=4,
    expiration=MONTHLY,
    **kw,
) -> dict:
    row = {
        "listed": True,
        "is_etf": False,
        "is_illiquid": False,
        "liquidity_rating": rating,
        "quote": _quote(*stock, at),
        "options": {"expiration": expiration, "call": _quote(*call, at), "put": _quote(*put, at)},
    }
    row.update(kw)
    return row


def _measurements(sym="AAA", days=DAYS, **kw) -> list[dict]:
    out = []
    for day in days:
        at = _at(day)
        out.append({"measured_at": at.isoformat(), "names": {sym: _row(at, **kw)}})
    return out


def _volumes(contracts=50_000, sym="AAA", days=DAYS) -> dict:
    """OCC volume by session, keyed the way OCC writes the underlying."""
    return {day: {bsu.to_occ(sym): contracts} for day in days}


def _status(measurements, sym="AAA", volumes=None) -> dict:
    volumes = _volumes(sym=sym) if volumes is None else volumes
    return bsu.build_universe({sym: {"vendor": {}}}, measurements, volumes)["names"][sym]


def test_a_tight_name_measured_in_enough_sessions_is_in():
    name = _status(_measurements())
    assert name["status"] == "in", name["reasons"]


def test_a_wide_option_keeps_a_name_out():
    # 2.00 x 2.20 is 10% of mid and 20 cents: over both legs of the bar.
    name = _status(_measurements(call=(2.00, 2.20)))
    assert name["status"] == "out"
    assert any(r.startswith("option spread") for r in name["reasons"])


def test_a_cheap_option_passes_on_the_absolute_leg():
    # 0.20 x 0.24 is 18% of mid but four cents wide: tight in the only sense a cheap option can be.
    name = _status(_measurements(call=(0.20, 0.24), put=(0.20, 0.24)))
    assert name["status"] == "in", name["reasons"]


def test_a_wide_stock_keeps_a_name_out():
    name = _status(_measurements(stock=(99.90, 100.10)))
    assert name["status"] == "out"
    assert any(r.startswith("stock spread") for r in name["reasons"])


def test_a_one_tick_low_priced_stock_passes():
    name = _status(_measurements(stock=(9.99, 10.00)))
    assert name["status"] == "in", name["reasons"]


def test_the_rating_is_a_guide_not_a_gate():
    """DELL traded 266k contracts on 2026-09-25 rated 2; LYG traded 22 rated 4. The rating is
    noted beside the verdict and never decides it."""
    name = _status(_measurements(rating=2))
    assert name["status"] == "in", name["reasons"]
    assert "tastytrade liquidity rating 2 of 4" in name["guides"]


def test_a_top_rating_does_not_rescue_a_name_nobody_trades():
    name = _status(_measurements(rating=4), volumes=_volumes(22))
    assert name["status"] == "out"
    assert any(r.startswith("option volume 22 contracts/day") for r in name["reasons"])


def test_the_illiquid_flag_is_a_guide_too():
    name = _status(_measurements(is_illiquid=True))
    assert name["status"] == "in" and "tastytrade flags it illiquid" in name["guides"]


def test_thin_option_volume_keeps_a_name_out():
    name = _status(_measurements(), volumes=_volumes(9_999))
    assert name["status"] == "out"


def test_option_volume_known_for_too_few_sessions_is_pending():
    name = _status(_measurements(), volumes=_volumes(days=DAYS[:2]))
    assert name["status"] == "pending"
    assert "option volume known for 2 of 3 sessions" in name["reasons"]


def test_a_session_whose_file_lacks_the_name_counts_as_zero_volume():
    vols = _volumes()
    vols[DAYS[1]] = {"OTHER": 1}
    vols[DAYS[2]] = {"OTHER": 1}
    assert _status(_measurements(), volumes=vols)["status"] == "out"


def test_a_share_class_is_keyed_the_way_occ_writes_it():
    # Halving OCC's sides into contracts is cherrypick.overview.occ's, tested there.
    assert bsu.to_occ("BRK.B") == "BRKB"


def test_an_index_or_retired_symbol_is_out():
    at = _at(DAYS[0])
    name = _status([{"measured_at": at.isoformat(), "names": {"AAA": {"listed": False}}}])
    assert name["status"] == "out" and "not a listed equity" in name["reasons"][0]


def test_too_few_sessions_is_pending_not_in():
    name = _status(_measurements(days=DAYS[:2]))
    assert name["status"] == "pending"
    assert "measured in 2 of 3 sessions" in " ".join(name["reasons"])


def test_two_readings_in_one_session_count_as_one_session():
    ms = _measurements(days=DAYS[:2])
    extra = _at(DAYS[1], "14:30")
    ms.append({"measured_at": extra.isoformat(), "names": {"AAA": _row(extra)}})
    assert _status(ms)["status"] == "pending"


def test_an_unmeasured_candidate_is_pending():
    vols = {d: {"AAA": 50_000, "BBB": 50_000} for d in DAYS}
    doc = bsu.build_universe({"AAA": {}, "BBB": {}}, _measurements(), vols)
    assert doc["names"]["BBB"]["status"] == "pending"
    assert doc["members"] == ["AAA"]


def test_the_median_decides_so_one_wide_session_does_not_evict_a_tight_name():
    ms = _measurements()
    wide = _at("2026-09-24")
    ms.append({"measured_at": wide.isoformat(), "names": {"AAA": _row(wide, call=(2.00, 2.40))}})
    assert _status(ms)["status"] == "in"


# --- quotes that must not be measured -----------------------------------------------------------


def test_an_overnight_quote_is_not_a_reading():
    """The weekend snapshot that motivated this: NMR 9.55 x 10.98 stamped at 07:00 ET."""
    at = _at(DAYS[0])
    stale = {"bid": 9.55, "ask": 10.98, "updated_at": _at(DAYS[0], "07:00").isoformat()}
    r = bsu.reading(_row(at, quote=stale), at)
    assert r["stock"] is None and "stock quote stale or one-sided" in r["notes"]


def test_a_quote_from_the_previous_session_is_not_a_reading():
    at = _at(DAYS[1])
    old = {"bid": 99.99, "ask": 100.01, "updated_at": _at(DAYS[0], "15:59").isoformat()}
    assert bsu.reading(_row(at, quote=old), at)["stock"] is None


def test_a_resting_quote_from_this_morning_is_still_a_reading():
    at = _at(DAYS[0])
    resting = {"bid": 99.99, "ask": 100.01, "updated_at": _at(DAYS[0], "09:45").isoformat()}
    assert bsu.reading(_row(at, quote=resting), at)["stock"] is not None


def test_freshness_is_judged_at_the_quote_own_fetch_time():
    """Option quotes arrive minutes after the run starts; they are not newer than the run."""
    start = _at(DAYS[0])
    fetched = start + timedelta(minutes=9)
    q = {"bid": 2.0, "ask": 2.02, "updated_at": (fetched - timedelta(seconds=5)).isoformat()}
    assert not bsu.quote_fresh(q, start)
    assert bsu.quote_fresh({**q, "fetched_at": fetched.isoformat()}, start)


def test_a_one_sided_quote_is_not_a_reading():
    assert bsu.spread(0, 1.0) is None and bsu.spread(1.1, 1.0) is None and bsu.spread(None, 1) is None


def test_measuring_only_inside_the_window():
    def et(hhmm):
        hh, mm = (int(x) for x in hhmm.split(":"))
        return datetime(2026, 9, 21, hh, mm, tzinfo=ET)

    assert bsu.in_window(et("11:00"), True)
    assert not bsu.in_window(et("09:45"), True)  # the opening minutes
    assert not bsu.in_window(et("15:45"), True)  # the closing auction's run-up
    assert not bsu.in_window(et("11:00"), False)  # a holiday or weekend
    assert not bsu.in_window(et("12:45"), True, "13:00")  # an early close


# --- candidates ---------------------------------------------------------------------------------


def test_follow_feed_futures_never_become_candidates():
    orders = {
        "1": {
            "trader_id": 1,
            "filled_at": "2026-09-25T14:00:00Z",
            "order_legs": [{"underlying_symbol": "/MNQZ6"}],
        },
        "2": {
            "trader_id": 1,
            "filled_at": "2026-09-25T15:00:00Z",
            "order_legs": [{"underlying_symbol": "MU"}],
        },
    }
    cands = bsu.follow_candidates(orders, {"1": "Tom"})
    assert list(cands) == ["MU"] and cands["MU"]["traders"] == ["Tom"]


def test_merging_the_same_orders_twice_adds_nothing():
    kept: dict = {}
    batch = [{"id": 7, "order_legs": []}, {"id": 8, "order_legs": []}]
    assert bsu.merge_orders(kept, batch) == 2
    assert bsu.merge_orders(kept, batch) == 0 and len(kept) == 2


def test_edition_candidates_count_each_edition_once():
    link = '<a href="x?symbol={s}">{s}</a>'
    eds = {
        "2026-09-21": link.format(s="AMD") * 3,
        "2026-09-22": link.format(s="AMD") + link.format(s="BRK.B"),
    }
    c = bsu.edition_candidates(eds)
    assert c["AMD"] == {"first": "2026-09-21", "last": "2026-09-22", "editions": 2}
    assert bsu.to_tastytrade("BRK.B") == "BRK/B"


def _sessions(n, **contracts):
    return {f"2026-09-{i + 1:02d}": dict(contracts) for i in range(n)}


def test_occ_volume_alone_makes_a_stock_a_candidate():
    vols = _sessions(20, BRKB=12_000, THIN=9_999, SPY=900_000)
    stocks = {"BRKB": "BRK.B", "THIN": "THIN"}
    c = bsu.occ_candidates(vols, stocks)
    assert list(c) == ["BRK.B"], "spelled the stock's way; a fund absent from `stocks` never enters"
    assert c["BRK.B"] == {"median_contracts": 12_000, "sessions": 20, "through": "2026-09-20"}


def test_occ_candidates_need_the_full_window_and_a_missing_session_counts_zero():
    assert bsu.occ_candidates(_sessions(19, AMD=50_000), {"AMD": "AMD"}) == {}
    vols = _sessions(20, AMD=50_000)
    for d in sorted(vols)[:10]:
        vols[d] = {}
    assert bsu.occ_candidates(vols, {"AMD": "AMD"})["AMD"]["median_contracts"] == 25_000
    for d in sorted(vols)[10:11]:
        vols[d] = {}
    assert bsu.occ_candidates(vols, {"AMD": "AMD"}) == {}, "11 of 20 sessions empty: median 0"


def test_occ_candidates_merge_beside_the_vendor_and_follow_entries():
    merged = bsu.merge_candidates({"AMD": {"editions": 2}}, {}, {"AMD": {"m": 1}, "NEW": {"m": 2}})
    assert merged == {"AMD": {"vendor": {"editions": 2}, "occ": {"m": 1}}, "NEW": {"occ": {"m": 2}}}
    assert bsu.merge_candidates({"AMD": {}}, {}) == {"AMD": {"vendor": {}}}


def test_choose_options_takes_the_atm_strike_of_the_monthly_never_a_nearer_weekly():
    """The 30 October weekly is nearer 30 days than the 16 October monthly, and was what the measure
    took until 2026-10-04. Weeklies quote wider, so the monthly is the name's spread."""
    exps = [
        {"expiration": "2026-09-18", "dte": 5, "strikes": [[100, "C5", "P5"]]},  # a monthly, too near
        {"expiration": "2026-10-16", "dte": 19, "strikes": [[95, "a", "b"], [100, "C19", "P19"]]},
        {
            "expiration": "2026-10-30",
            "dte": 33,
            "strikes": [[95, "c", "d"], [100, "C33", "P33"], [105, "e", "f"]],
        },
        {"expiration": "2026-11-20", "dte": 54, "strikes": [[100, "C54", "P54"]]},
    ]
    pick = bsu.choose_options(exps, 101.0)
    assert (pick["dte"], pick["strike"], pick["call"], pick["put"]) == (19, 100.0, "C19", "P19")
    assert bsu.choose_options(exps[:1], 101.0) is None
    assert bsu.choose_options([exps[2]], 101.0) is None, "a weekly alone is no reading at all"


def test_the_monthly_is_the_third_friday_or_the_trading_day_before_a_holiday():
    assert bsu.monthly_expiry(2026, 10).isoformat() == "2026-10-16"
    assert bsu.monthly_expiry(2025, 4).isoformat() == "2025-04-17"  # Good Friday, 2025-04-18
    assert bsu.monthly_expiry(2027, 6).isoformat() == "2027-06-17"  # Juneteenth observed, 06-18
    assert bsu.is_monthly("2026-10-16") and bsu.is_monthly("2025-04-17")
    assert not bsu.is_monthly("2026-10-30")  # an end-of-month weekly
    assert not bsu.is_monthly("2026-10-09") and not bsu.is_monthly("2025-04-18")
    assert not bsu.is_monthly(None) and not bsu.is_monthly("")


# --- the changeover to the monthly ---------------------------------------------------------------


def test_until_a_name_has_three_monthly_sessions_it_is_judged_on_its_earlier_readings():
    """A name measured nearest 30 days in three sessions keeps that verdict while the monthly builds
    up, and the reason says which expiry it read -- no three-day gap in which everything is pending."""
    earlier = _measurements(expiration=WEEKLY, call=(2.00, 2.20))  # 10% wide
    monthly = _measurements(days=LATER[:2], call=(2.00, 2.04))  # tight, two sessions only
    name = _status(earlier + monthly)
    assert name["status"] == "out"
    assert name["medians"]["option"]["expiry"] == "nearest 30 days"
    assert name["medians"]["option"]["monthly_sessions"] == 2
    assert any("the monthly has 2 of 3 sessions" in r for r in name["reasons"])


def test_three_monthly_sessions_decide_alone_and_the_two_are_never_pooled():
    """Wide on the weekly, tight on the monthly: once the monthly has three sessions only it counts.
    Pooled, the median of three wide and three tight sessions would land between them."""
    earlier = _measurements(expiration=WEEKLY, call=(2.00, 2.20))
    monthly = _measurements(days=LATER, call=(2.00, 2.04))
    name = _status(earlier + monthly)
    assert name["status"] == "in"
    assert name["medians"]["option"]["expiry"] == "monthly"
    assert name["medians"]["option"]["sessions"] == 3
    # And the other way round: tight on the weekly cannot rescue a name wide on the monthly.
    flipped = _status(
        _measurements(expiration=WEEKLY, call=(2.00, 2.04)) + _measurements(days=LATER, call=(2.00, 2.20))
    )
    assert flipped["status"] == "out" and flipped["medians"]["option"]["expiry"] == "monthly"


def test_a_name_first_measured_after_the_changeover_waits_for_the_monthly():
    name = _status(_measurements(days=LATER[:2]))
    assert name["status"] == "pending"
    assert "option spread measured in 2 of 3 sessions on the monthly" in name["reasons"]


def test_a_reading_says_whether_it_read_the_monthly():
    at = _at(DAYS[0])
    assert bsu.reading(_row(at), at)["option"]["monthly"] is True
    assert bsu.reading(_row(at, expiration=WEEKLY), at)["option"]["monthly"] is False


# --- the bar itself -----------------------------------------------------------------------------


def test_the_strict_bar_is_not_loosened():
    """The strict bar was chosen on 2026-09-27. Loosening it is a decision to write down, not an
    edit to slip in, so these fail loudly if any limit moves the permissive way."""
    r = bsu.RULE
    assert r["min_option_volume"] >= 10_000
    assert r["stock_max_spread_pct"] <= 0.0005 and r["stock_max_spread_abs"] <= 0.01
    assert r["option_max_spread_pct"] <= 0.03 and r["option_max_spread_abs"] <= 0.05
    assert r["min_sessions"] >= 3


def test_the_follow_feed_is_asked_slowly():
    # OCC's pacing is the shared fetcher's (scripts/fetch_market_files.py), pinned in overview's tests.
    assert bsu.FOLLOW_PAUSE_RANGE_S[0] >= 5 and bsu.TT_PAUSE_S >= 1.0


def test_a_name_never_measured_is_out_once_its_volume_is_known_to_be_thin():
    doc = bsu.build_universe({"THIN": {}, "BUSY": {}}, [], {d: {"THIN": 50, "BUSY": 90_000} for d in DAYS})
    assert doc["names"]["THIN"]["status"] == "out"
    assert doc["names"]["BUSY"]["status"] == "pending"


def test_thin_is_only_decided_on_enough_sessions():
    assert not bsu.volume_too_thin([50, 50])
    assert bsu.volume_too_thin([50, 50, 50])
    assert not bsu.volume_too_thin([50, 20_000, 20_000])


# --- the tastytrade watchlist -------------------------------------------------------------------

PINNED = ["SPX", "NDX", "SPY", "QQQ", "IWM"]


def _ours(*symbols, pinned=True):
    return {"group_name": bsu.WATCHLIST_GROUP, "symbols": (PINNED if pinned else []) + list(symbols)}


def test_the_first_sync_creates_the_list_with_the_pinned_symbols_first():
    plan = bsu.watchlist_plan(["MSFT", "BRK.B", "AAPL", "SPY"], None)
    assert plan["action"] == "create"
    assert plan["entries"] == PINNED + ["AAPL", "BRK/B", "MSFT"]


def test_with_no_members_yet_the_list_starts_with_the_pinned_symbols():
    plan = bsu.watchlist_plan([], None)
    assert plan["action"] == "create" and plan["entries"] == PINNED


def test_the_pinned_symbols_are_never_removed():
    """SPX, NDX, SPY, QQQ and IWM stay whether or not the universe holds them."""
    plan = bsu.watchlist_plan(["AAPL", "MSFT"], _ours("AAPL", "MSFT", "INTC"))
    assert plan["action"] == "replace" and not set(plan["remove"]) & set(PINNED)
    assert plan["entries"][:5] == PINNED


def test_a_list_missing_a_pinned_symbol_gets_it_back():
    have = {"group_name": bsu.WATCHLIST_GROUP, "symbols": ["SPX", "SPY", "AAPL"]}
    plan = bsu.watchlist_plan(["AAPL"], have)
    assert plan["action"] == "replace" and plan["add"] == ["IWM", "NDX", "QQQ"]


def test_indexes_go_in_as_indexes():
    body = bsu.watchlist_body(PINNED + ["AAPL"])
    types = {e["symbol"]: e["instrument-type"] for e in body["watchlist-entries"]}
    assert types == {
        "SPX": "Index",
        "NDX": "Index",
        "SPY": "Equity",
        "QQQ": "Equity",
        "IWM": "Equity",
        "AAPL": "Equity",
    }
    assert body["group-name"] == bsu.WATCHLIST_GROUP and body["name"] == bsu.WATCHLIST_NAME


def test_a_same_named_list_the_script_did_not_make_is_never_replaced():
    """A replace drops every entry left out, so a person's own list of that name would be wiped."""
    plan = bsu.watchlist_plan(["AAPL"], {"group_name": "default", "symbols": ["TSLA", "F"]})
    assert plan["action"] == "refuse" and "will not replace it" in plan["reason"]


def test_a_sync_replaces_with_the_adds_and_removes_it_reports():
    plan = bsu.watchlist_plan(["AAPL", "MSFT", "NVDA"], _ours("AAPL", "MSFT", "INTC"))
    assert plan["action"] == "replace"
    assert (plan["add"], plan["remove"]) == (["NVDA"], ["INTC"])


def test_an_unchanged_universe_sends_nothing():
    assert bsu.watchlist_plan(["AAPL", "MSFT"], _ours("MSFT", "AAPL"))["action"] == "none"


def test_an_empty_universe_never_strips_the_list_to_its_pins():
    """Not even when a large cut is allowed."""
    assert bsu.watchlist_plan([], _ours("AAPL", "MSFT"), allow_shrink=True)["action"] == "refuse"


def test_a_collapse_of_more_than_half_is_refused_unless_allowed():
    """Counted over the universe's names only: the five pins must not dilute the cut."""
    have = _ours(*"ABCDEFGHIJ")
    assert bsu.watchlist_plan(list("ABCD"), have)["action"] == "refuse"
    assert bsu.watchlist_plan(list("ABCD"), have, allow_shrink=True)["action"] == "replace"
    assert bsu.watchlist_plan(list("ABCDEF"), have)["action"] == "replace"


# --- sectors ------------------------------------------------------------------------------------


def _table(*rows):
    link = '<a href="x?symbol={s}">{s}</a>'
    body = "".join(
        f'<tr><td style="x" valign="top">{sector}</td><td>+1</td><td>'
        + ", ".join(link.format(s=s) for s in syms)
        + "</td></tr>"
        for sector, syms in rows
    )
    head = '<table><tr><th style="x">Sector</th><th>Net</th></tr>'
    return head + body + "</table><p>The three shades show...</p>"


def test_the_first_row_of_the_table_is_read():
    assert bsu.edition_sectors(_table(("Technology", ["AAPL"]), ("Energy", ["XOM"]))) == {
        "AAPL": "Technology",
        "XOM": "Energy",
    }


def test_old_labels_map_onto_the_sept_25_set_without_counting_as_a_change():
    eds = {
        "2026-09-24": _table(("Financial Services", ["GS"]), ("Consumer Cyclical", ["HD"])),
        "2026-09-25": _table(("Financials", ["GS"]), ("Consumer Discretionary", ["HD"])),
    }
    doc = bsu.sector_map(eds)
    assert doc["sectors"]["GS"]["sector"] == "Financials"
    assert doc["sectors"]["HD"]["sector"] == "Consumer Discretionary"
    assert doc["changes"] == []


def test_a_name_moving_sector_is_a_change():
    eds = {"2026-09-24": _table(("Technology", ["UBER"])), "2026-09-25": _table(("Industrials", ["UBER"]))}
    doc = bsu.sector_map(eds)
    assert doc["sectors"]["UBER"]["sector"] == "Industrials"
    assert any(c.startswith("UBER changed sector") for c in doc["changes"])


def test_a_new_label_is_a_change():
    doc = bsu.sector_map({"2026-10-01": _table(("Information Technology", ["AAPL"]))})
    assert any("new sector label 'Information Technology'" in c for c in doc["changes"])


def test_hand_set_sectors_fill_gaps_and_an_edition_that_contradicts_one_is_a_change():
    eds = {"2026-09-25": _table(("Technology", ["MSFT"]))}
    doc = bsu.sector_map(eds, {"AAPL": "Technology", "MSFT": "Communication Services"})
    assert doc["sectors"]["AAPL"] == {"sector": "Technology", "source": "manual"}
    assert doc["sectors"]["MSFT"]["sector"] == "Technology"
    assert any(c.startswith("MSFT is hand-set") for c in doc["changes"])


def test_a_name_judged_illiquid_is_out_whatever_its_readings_say():
    """Decided 2026-10-07: a name the liquidity verdict holds illiquid is not measured between sweeps,
    so it must be out on the verdict -- left to its ageing readings it would drift to pending."""
    verdict = {
        "verdict": "illiquid",
        "reasons": ["no weekly options (1 expiries in 35 days)"],
        "judged_on": "D",
    }
    doc = bsu.build_universe({"AAA": {"vendor": {}}}, _measurements(), _volumes(), illiquid={"AAA": verdict})
    assert doc["names"]["AAA"]["status"] == "out"
    assert doc["names"]["AAA"]["reasons"] == [
        "judged illiquid on D: no weekly options (1 expiries in 35 days)"
    ]
    assert doc["members"] == []
    # The same name without the verdict is in, so it is the verdict that moved it.
    assert bsu.build_universe({"AAA": {"vendor": {}}}, _measurements(), _volumes())["members"] == ["AAA"]


# --- the sync record: read back after a write, and a history of what changed -------------------------


def test_a_written_list_that_reads_back_the_same_is_verified():
    check = bsu.sync_check(["SPX", "AAPL"], ["AAPL", "SPX"])
    assert check == {"verified": True, "missing": [], "extra": []}


def test_a_written_list_that_reads_back_different_says_what_differs():
    check = bsu.sync_check(["SPX", "AAPL", "MSFT"], ["SPX", "AAPL", "TSLA"])
    assert check == {"verified": False, "missing": ["MSFT"], "extra": ["TSLA"]}


def test_a_list_that_is_gone_after_the_write_is_not_verified():
    check = bsu.sync_check(["SPX", "AAPL"], None)
    assert check["verified"] is False
    assert check["missing"] == ["AAPL", "SPX"]


def test_the_record_of_a_write_carries_the_diff_and_the_read_back():
    plan = {"action": "replace", "applied": True, "add": ["NVDA"], "remove": ["INTC"]}
    rec = bsu.sync_record("2026-12-10T23:00:00+00:00", plan, {"verified": True, "missing": [], "extra": []})
    assert rec["added"] == ["NVDA"] and rec["removed"] == ["INTC"]
    assert rec["applied"] is True and rec["verified"] is True


def test_the_record_of_a_preview_is_never_called_verified():
    plan = {"action": "replace", "applied": False, "add": ["NVDA"], "remove": []}
    rec = bsu.sync_record("2026-12-10T23:00:00+00:00", plan, None)
    assert rec["applied"] is False and rec["verified"] is None


def test_the_record_of_a_refusal_keeps_its_reason():
    plan = {
        "action": "refuse",
        "applied": False,
        "add": [],
        "remove": ["A", "B"],
        "reason": "would remove 2 of 2",
    }
    rec = bsu.sync_record("2026-12-10T23:00:00+00:00", plan, None)
    assert rec["action"] == "refuse" and rec["reason"] == "would remove 2 of 2"


def test_only_a_change_or_a_refusal_enters_the_history():
    assert bsu.sync_is_history({"action": "replace"})
    assert bsu.sync_is_history({"action": "create"})
    assert bsu.sync_is_history({"action": "refuse"})
    assert not bsu.sync_is_history({"action": "none"})


def test_chains_are_listed_to_63_days_while_the_verdict_still_reads_14_to_60():
    """The income fetch's 28-63 day fallbacks read listings seeded from this file (2026-12-18), so
    they are listed to 63 days; the liquidity verdict's monthly is still chosen inside 14-60."""
    assert bsu.RULE["listing_dte_range"] == (14, 63)
    assert bsu.RULE["option_dte_range"] == (14, 60)
    far = {"expiration": "2027-02-19", "dte": 63, "strikes": [[100.0, "C", "P"]]}
    assert bsu.choose_options([far], 100.0) is None

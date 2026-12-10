"""The backtest suggestion (#1201): an automation not wholly backtested is told what its blocks read and
whether our stores cover it; one wholly backtested is told nothing. Our own stores are asked first; a
licensed store only where they fall short and the licence allows new work."""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import date

import pytest
from cherrypick.core import calendar as cal
from cherrypick.core import sources as src

from cherrypick.automations import arms, enrollment
from cherrypick.automations.licence import allows_new_work as real_allows_new_work

A = arms.load_arms()
TODAY = date(2026, 11, 16)


def fake_coverage(covered: set[str]):
    calls = []

    def coverage(
        inventory, field, symbol, start, end, *, cadence=None, expiry=None, licensed=False, only=None, **_
    ):
        calls.append({"field": field, "symbol": symbol, "start": start, "end": end, "cadence": cadence,
                      "expiry": expiry, "licensed": licensed})  # fmt: skip
        ok = field in covered
        # The registry's own shape: `best` is a source name, `sources` each candidate with its span.
        part = {"source": f"part-{field}", "first": "2026-10-13", "last": "2026-11-13", "covers": False,
                "why": "starts 2026-10-13, after 2025-11-16"}  # fmt: skip
        return {"covered": ok, "best": f"src-{field}" if ok else None, "sources": [] if ok else [part]}

    coverage.calls = calls
    return coverage


def fresh(name="mine", **changes):
    a = copy.deepcopy(A["long-put-1030"])
    a.pop("register")
    a.update(name=name, **changes)
    return a


def test_a_wholly_backtested_automation_is_told_nothing():
    assert enrollment.suggestion(A["iron-condor-1345"], {}, TODAY, fake_coverage(set())) is None


def test_an_automation_not_backtested_is_told_what_it_reads_and_whether_it_is_covered():
    cov = fake_coverage({"chain", "greeks", "spot"})
    s = enrollment.suggestion(fresh(), {}, TODAY, cov)
    assert s["blocks"] == list(enrollment.BLOCKS) and s["possible"] is True
    assert s["window"] == ["2025-11-13", "2026-11-13"]  # up to Friday, the last finished session
    assert all(c["licensed"] is False and c["symbol"] == "SPX" for c in cov.calls)
    assert {r["field"] for r in s["needs"]} >= {"chain"}
    assert all(r["covered"] and r["source"] == f"src-{r['field']}" for r in s["needs"])
    short = enrollment.suggestion(fresh(), {}, TODAY, fake_coverage(set()))
    assert short["possible"] is False and not any(r["covered"] for r in short["needs"])
    assert short["needs"][0]["nearest"] == {
        "source": "part-chain",
        "first": "2026-10-13",
        "last": "2026-11-13",
        "why": "starts 2026-10-13, after 2025-11-16",
    }


def test_a_changed_block_alone_asks_for_a_backtest():
    arm = copy.deepcopy(A["iron-condor-1345"])
    arm["exit"] = {**arm["exit"], "close_at_dte": 1}
    s = enrollment.suggestion(arm, {}, TODAY, fake_coverage({"chain", "greeks"}))
    assert s["blocks"] == ["exit"]


def test_the_needs_follow_the_blocks():
    zero = fresh(expiry={"kind": "dte", "days": 0})
    assert enrollment.needs(zero)[0] == {"field": "chain", "expiry": "0dte", "cadence": "1m"}
    assert enrollment.needs(fresh(expiry={"kind": "dte", "days": 1}))[0]["expiry"] == "1dte"
    month = fresh(expiry={"kind": "between", "min": 30, "max": 60})
    assert enrollment.needs(month)[0]["expiry"] == "all"
    # daily when the window holds the end-of-day chains' 15:59 tick, by the engine's own window test
    for at, window, cadence in (
        ("15:55", 5, "1d"),
        ("15:59", 1, "1d"),
        ("15:54", 5, "1m"),
        ("16:00", 5, "1m"),
    ):
        close = fresh(entry={"kind": "time", "at": at, "window": window})
        assert enrollment.needs(close)[0]["cadence"] == cadence, at
    by_delta = fresh(
        legs=[{"name": "p", "right": "P", "side": -1, "strike": {"rule": "delta", "delta": -0.3}}]
    )
    assert "greeks" in {n["field"] for n in enrollment.needs(by_delta)}
    by_price = fresh(
        legs=[{"name": "p", "right": "P", "side": -1, "strike": {"rule": "prev_close", "points": 0}}]
    )
    assert "greeks" not in {n["field"] for n in enrollment.needs(by_price)}
    orb = fresh(entry={"kind": "orb", "minutes": 30, "direction": "above", "latest": "13:00"})
    assert {"field": "spot", "cadence": "1m"} in enrollment.needs(orb)


def test_every_need_must_be_covered_for_the_backtest_to_be_possible():
    arm = fresh(legs=[{"name": "p", "right": "P", "side": -1, "strike": {"rule": "delta", "delta": -0.3}}])
    s = enrollment.suggestion(arm, {}, TODAY, fake_coverage({"chain"}))  # the greeks are not covered
    assert [r["covered"] for r in s["needs"]] == [True, False] and s["possible"] is False


def test_the_status_carries_a_suggestion_for_an_automation_not_backtested(tmp_path):
    from cherrypick.automations import config as config_mod
    from cherrypick.automations import db, paper_loop

    config = {"automations": {"mine": fresh()}}
    loaded = config_mod.load_arms(config)
    st = paper_loop.run_status(config, loaded, db.connect(str(tmp_path / "p.db")), cache_path="none")
    assert set(st["backtest_suggestions"]) == {"mine"}  # the shipped eight are wholly backtested
    assert st["backtest_suggestions"]["mine"]["possible"] is False  # no inventory in a test home


def vendor_only_coverage():
    """Our own stores hold nothing; the vendor's (licensed) covers every need."""
    calls = []

    def coverage(
        inventory, field, symbol, start, end, *, cadence=None, expiry=None, licensed=False, only=None, **_
    ):
        calls.append(licensed)
        if licensed:
            return {"covered": True, "best": f"vendor-{field}", "sources": []}
        part = {
            "source": f"own-{field}",
            "first": "2026-10-13",
            "last": "2026-11-13",
            "why": "starts 2026-10-13",
        }
        return {"covered": False, "best": None, "sources": [part]}

    coverage.calls = calls
    return coverage


def test_a_licensed_store_is_never_asked_unless_the_licence_allows_new_work():
    cov = vendor_only_coverage()
    s = enrollment.suggestion(fresh(), {}, TODAY, cov)
    assert s["possible"] is False and s["licensed"] is False
    assert cov.calls and not any(cov.calls)  # only our own stores were asked
    assert all(r["licensed"] is False for r in s["needs"])


def test_where_our_stores_fall_short_a_licensed_store_covers_and_says_so():
    s = enrollment.suggestion(fresh(), {}, TODAY, vendor_only_coverage(), licensed_ok=True)
    assert s["possible"] is True and s["licensed"] is True
    assert all(r["licensed"] and r["source"] == f"vendor-{r['field']}" for r in s["needs"])


def test_our_own_store_is_preferred_and_the_vendor_not_asked_when_it_covers():
    cov = fake_coverage({"chain", "greeks", "spot"})
    s = enrollment.suggestion(fresh(), {}, TODAY, cov, licensed_ok=True)
    assert s["possible"] is True and s["licensed"] is False
    # The last year's needs ask our own stores only; the windows list asks the vendor's spans (the
    # inventory cache, no vendor call) to offer a longer history where it reaches further back.
    assert all(c["licensed"] is False for c in cov.calls if c["start"] == s["window"][0])


def test_the_suggestions_ask_the_licence_once_and_only_when_a_backtest_falls_short(monkeypatch):
    from cherrypick.core import sources

    from cherrypick.automations import paper_loop

    monkeypatch.setattr(sources, "coverage", vendor_only_coverage())
    asked = []

    def licence():
        asked.append(1)
        return True

    out = paper_loop.backtest_suggestions({"a": fresh("a"), "b": fresh("b")}, TODAY, licence=licence)
    assert len(asked) == 1 and all(s["possible"] and s["licensed"] for s in out.values())
    asked.clear()
    shut = paper_loop.backtest_suggestions({"a": fresh("a")}, TODAY, licence=lambda: asked.append(1) or False)
    assert len(asked) == 1 and shut["a"]["possible"] is False and shut["a"]["licensed"] is False
    asked.clear()
    monkeypatch.setattr(sources, "coverage", fake_coverage({"chain", "greeks", "spot"}))
    paper_loop.backtest_suggestions({"a": fresh("a")}, TODAY, licence=lambda: asked.append(1) or True)
    assert asked == []  # our own stores cover it: the licence is not asked


def test_the_licence_reads_as_allowing_new_work_only_on_a_plain_active_answer():
    def answer(stdout, code=0):
        return lambda *a, **k: subprocess.CompletedProcess([], code, stdout=stdout, stderr="")

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("python", 60)

    assert real_allows_new_work(run=answer(json.dumps({"license": {"active": True}}))) is True
    assert real_allows_new_work(run=answer(json.dumps({"license": {"active": False}}))) is False
    assert real_allows_new_work(run=answer(json.dumps({"license": {"active": "true"}}))) is False
    assert real_allows_new_work(run=answer(json.dumps({"license": {"active": True}}), code=1)) is False
    assert real_allows_new_work(run=answer("not json")) is False
    assert real_allows_new_work(run=answer(json.dumps({"other": 1}))) is False
    assert real_allows_new_work(run=boom) is False


def _sources(**by):
    """A coverage stand-in answering per (field, expiry): a covering store's row, or none at all."""

    def coverage(
        inventory, field, symbol, start, end, *, cadence=None, expiry=None, licensed=False, only=None, **_
    ):
        hit = by.get(expiry)
        if hit is None:
            return {"covered": False, "best": None, "sources": []}
        return {"covered": True, "best": hit["source"], "sources": [hit]}

    return coverage


def test_a_monthly_rule_asks_for_monthlies_and_the_run_ends_where_the_store_does():
    arm = fresh(expiry={"kind": "between", "min": 45, "max": 60, "monthly": True},
                entry={"kind": "time", "at": "15:55", "window": 5})  # fmt: skip
    assert enrollment.needs(arm)[0] == {"field": "chain", "expiry": "monthly", "cadence": "1d"}
    dolt = {"source": "dolt-chains", "first": "2019-02-09", "through": "2026-11-12"}  # a session behind
    s = enrollment.suggestion(arm, {}, TODAY, _sources(monthly=dolt))
    assert s["possible"] and s["window"][1] == "2026-11-12"
    assert {n["through"] for n in s["needs"]} == {"2026-11-12"}


def test_a_need_no_store_holds_says_so_and_names_monthlies_when_they_would_cover():
    arm = fresh(
        expiry={"kind": "between", "min": 45, "max": 60}, entry={"kind": "time", "at": "15:55", "window": 5}
    )
    dolt = {"source": "dolt-chains", "first": "2019-02-09", "through": "2026-11-13"}
    s = enrollment.suggestion(arm, {}, TODAY, _sources(monthly=dolt))
    chain = s["needs"][0]
    assert not s["possible"] and chain["expiry"] == "all"
    assert chain["why"] == "none of our stores holds all expiries at 1d"
    assert chain["monthly"] == {"source": "dolt-chains", "first": "2019-02-09", "through": "2026-11-13"}
    assert "monthly" not in enrollment.suggestion(arm, {}, TODAY, _sources())["needs"][0]


def _licensed_monthlies(own=None):
    """Our own stores hold no monthlies at five minutes, or `own` where given; a licensed store holds
    them. Every expiry is held by nobody."""
    calls = []
    vendor = {"source": "vendor-mid-spy", "first": "2020-01-02", "through": "2026-11-13"}

    def coverage(
        inventory, field, symbol, start, end, *, cadence=None, expiry=None, licensed=False, only=None, **_
    ):
        calls.append((field, expiry, licensed))
        hit = (vendor if licensed else own) if expiry == "monthly" else None
        if hit is None:
            return {"covered": False, "best": None, "sources": []}
        return {"covered": True, "best": hit["source"], "sources": [hit]}

    coverage.calls = calls
    return coverage


def test_monthlies_a_licensed_store_covers_are_named_only_where_the_licence_allows_new_work():
    arm = fresh(symbol="SPY", expiry={"kind": "at_least", "days": 14},
                entry={"kind": "time", "at": "15:30", "window": 5})  # fmt: skip
    s = enrollment.suggestion(arm, {}, TODAY, _licensed_monthlies(), licensed_ok=True)
    chain = s["needs"][0]
    assert chain["expiry"] == "all" and not chain["covered"]
    assert chain["monthly"] == {
        "source": "vendor-mid-spy",
        "first": "2020-01-02",
        "through": "2026-11-13",
        "licensed": True,
    }
    shut = _licensed_monthlies()
    s = enrollment.suggestion(arm, {}, TODAY, shut)
    assert "monthly" not in s["needs"][0]
    assert not any(licensed for _f, expiry, licensed in shut.calls if expiry == "monthly")
    # Our own store is preferred, and the licensed one not asked, when it holds the monthlies.
    dolt = {"source": "dolt-chains", "first": "2019-02-09", "through": "2026-11-13"}
    own = _licensed_monthlies(dolt)
    s = enrollment.suggestion(arm, {}, TODAY, own, licensed_ok=True)
    assert s["needs"][0]["monthly"] == dolt
    assert not any(licensed for _f, expiry, licensed in own.calls if expiry == "monthly")


def test_the_driver_replays_a_chain_only_from_a_store_it_can_read():
    """A same-day chain from a recorder-schema store, a later expiry at the close from end-of-day chains,
    and one inside the session from the full set's 1- and 5-minute stores; never a study's own intraday
    store, and never an intraday store for a close entry."""
    by = src.by_name
    zero = {"field": "chain", "expiry": "0dte", "cadence": "1m"}
    assert enrollment.replays(zero, by("recorded-0dte")) and enrollment.replays(
        zero, by("vendor-0dte-spx-60s")
    )
    daily = {"field": "chain", "expiry": "monthly", "cadence": "1d"}
    assert enrollment.replays(daily, by("dolt-chains")) and enrollment.replays(daily, by("vendor-eod-chains"))
    assert not enrollment.replays(daily, by("vendor-mid-spy"))
    intraday = {"field": "chain", "expiry": "1dte", "cadence": enrollment.INTRADAY_CADENCE}
    assert enrollment.replays(intraday, by("vendor-near-spy")) and enrollment.replays(
        intraday, by("vendor-mid-spy")
    )
    assert not enrollment.replays(intraday, by("vendor-intraday-chains"))
    assert not enrollment.replays(intraday, by("dolt-chains"))
    assert enrollment.replays({"field": "spot", "cadence": "1m"}, by("spot-trail"))


def _span(first, last, sessions):
    return {"store": {"first": first, "last": last, "sessions": sessions}}


def test_a_store_the_driver_cannot_read_never_covers_a_need():
    """Over a real coverage call: SPY's middle store would cover a monthly at the close, but the driver
    reads only end-of-day chains for it, so the suggestion takes those or nothing."""
    days = src.trading_days("2020-01-02", "2026-11-13")
    inv = {"sources": {"vendor-mid-spy": _span("2020-01-02", "2026-11-13", days)}}
    arm = fresh(symbol="SPY", expiry={"kind": "between", "min": 45, "max": 60, "monthly": True},
                entry={"kind": "time", "at": "15:55", "window": 5})  # fmt: skip
    s = enrollment.suggestion(arm, inv, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert chain["covered"] is False and chain["source"] is None
    inv["sources"]["vendor-eod-chains"] = {
        "symbols": {"SPY": {"first": "2020-01-02", "last": "2026-11-13", "sessions": days}}
    }
    s = enrollment.suggestion(arm, inv, TODAY, src.coverage, licensed_ok=True)
    assert next(n for n in s["needs"] if n["field"] == "chain")["source"] == "vendor-eod-chains"


def test_an_intraday_entry_on_a_later_expiry_reads_the_intraday_stores_or_says_none_holds_it():
    arm = fresh(
        symbol="SPY", expiry={"kind": "dte", "days": 1}, entry={"kind": "time", "at": "10:30", "window": 5}
    )
    days = src.trading_days("2020-01-02", "2026-11-13")
    assert enrollment.needs(arm)[0] == {"field": "chain", "expiry": "1dte", "cadence": "5m"}
    inv = {"sources": {"vendor-near-spy": _span("2020-01-02", "2026-11-13", days)}}
    s = enrollment.suggestion(arm, inv, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert s["possible"] is True and chain["source"] == "vendor-near-spy"
    s = enrollment.suggestion(arm, {"sources": {}}, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert s["possible"] is False and chain["why"] == enrollment.NO_REPLAY


def _held(**spans):
    """An inventory doc: each source's SPY span, as `inventory.run` writes one."""
    out = {}
    for name, (first, last, density) in spans.items():
        span = {"first": first, "last": last, "sessions": round(src.trading_days(first, last) * density)}
        out[name] = {"symbols": {"SPY": span}, "store": span}
    return {"sources": out}


MONTHLY = {"expiry": {"kind": "between", "min": 45, "max": 60, "monthly": True},
           "entry": {"kind": "time", "at": "15:55", "window": 5}, "symbol": "SPY"}  # fmt: skip


def test_the_windows_offer_the_last_year_and_everything_held_our_own_first():
    inv = _held(
        **{
            "dolt-chains": ("2019-02-11", "2026-11-13", 0.67),
            "stock-history": ("2010-01-04", "2026-11-13", 1.0),
        }
    )
    arm = fresh(**MONTHLY)
    ws = enrollment.windows(arm, inv, TODAY, src.coverage)
    assert [(w["source"], w["start"]) for w in ws] == [
        ("dolt-chains", "2025-11-13"),
        ("dolt-chains", "2019-02-11"),
    ]
    assert ws[1]["thin"] is True and ws[1]["density"] < src.DENSE and ws[0]["licensed"] is False
    assert ws[1]["holds"] == src.by_name("dolt-chains").holds
    assert enrollment.suggestion(arm, inv, TODAY, src.coverage)["windows"] == ws


def test_a_licensed_window_only_where_it_reaches_further_back_and_only_when_allowed():
    inv = _held(**{"dolt-chains": ("2019-02-11", "2026-11-13", 0.67),
                   "vendor-eod-chains": ("2016-01-04", "2026-11-13", 1.0)})  # fmt: skip
    arm = fresh(**MONTHLY)
    assert all(not w["licensed"] for w in enrollment.windows(arm, inv, TODAY, src.coverage))
    ws = enrollment.windows(arm, inv, TODAY, src.coverage, licensed_ok=True)
    lic = [w for w in ws if w["licensed"]]
    assert [(w["source"], w["start"]) for w in lic] == [("vendor-eod-chains", "2016-01-04")]


def test_a_store_that_stopped_early_offers_its_span_and_a_sample_store_is_not_offered():
    inv = _held(
        **{
            "dolt-chains": ("2019-02-11", "2026-10-09", 0.9),
            "vendor-eod-chains": ("2016-01-04", "2026-11-13", 0.01),
        }
    )
    ws = enrollment.windows(fresh(**MONTHLY), inv, TODAY, src.coverage, licensed_ok=True)
    assert {w["end"] for w in ws} == {"2026-10-09"}
    assert all(w["source"] == "dolt-chains" for w in ws)


def test_an_underlying_added_to_the_full_set_is_covered_from_the_shared_store_by_its_own_span():
    """The shared `added` store holds every addition, keyed by symbol: its per-symbol span confirms the
    one asked for and refuses one never added. The suggestion says which underlyings are the set's own."""
    days = src.trading_days("2025-11-03", "2026-11-13")
    span = {"first": "2025-11-03", "last": "2026-11-13", "sessions": days}
    inv = {"sources": {"vendor-0dte-added-60s": {"symbols": {"ABC": span}, "store": span}}}
    added = enrollment.suggestion(fresh(symbol="ABC"), inv, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in added["needs"] if n["field"] == "chain")
    assert added["possible"] and chain["source"] == "vendor-0dte-added-60s" and added["full_set"] is False
    other = enrollment.suggestion(fresh(symbol="XYZ"), inv, TODAY, src.coverage, licensed_ok=True)
    assert not other["possible"] and other["full_set"] is False
    assert enrollment.suggestion(fresh(symbol="SPY"), inv, TODAY, src.coverage)["full_set"] is True


def _double_calendar(near_days: int, far_days: int, **changes):
    """An SPX double calendar entered inside the session, both expiries by `dte` (#1573)."""

    def leg(name, action, side, strike, **far):
        return {"name": name, "action": action, "qty": 1, "side": side, "strike": strike, **far}

    legs = [
        leg("L1", "STO", "put", {"rule": "delta", "target": 0.2}),
        leg("L2", "BTO", "put", {"rule": "same_as", "leg": "L1"}, expiry="far"),
        leg("L3", "STO", "call", {"rule": "delta", "target": 0.15}),
        leg("L4", "BTO", "call", {"rule": "same_as", "leg": "L3"}, expiry="far"),
    ]
    arm = fresh(
        symbol="SPX",
        expiry={"kind": "dte", "days": near_days},
        far_expiry={"kind": "dte", "days": far_days},
        entry={"kind": "time", "at": "15:30", "window": 5},
        legs=[arms.internal_leg(g)[0] for g in legs],
        exit={"close_before_expiry_min": 30},
    )
    arm.update(changes)
    return arm


def _full_set_spx(symbol="SPX"):
    days = src.trading_days("2020-01-02", "2026-11-13")
    span = {"first": "2020-01-02", "last": "2026-11-13", "sessions": days}
    names = (f"vendor-near-{symbol.lower()}", f"vendor-mid-{symbol.lower()}")
    return {"sources": {name: {"symbols": {symbol: span}, "store": span} for name in names}}


def test_an_expiry_rule_spans_the_days_it_can_land_on_or_has_no_bound():
    assert enrollment.span({"kind": "dte", "days": 2}) == (2, 2)
    assert enrollment.span({"kind": "dte", "days": 5, "tolerance": 2}) == (3, 7)
    assert enrollment.span({"kind": "calendar", "days": 7}) == (7, 7)
    assert enrollment.span({"kind": "between", "min": 3, "max": 6}) == (3, 6)
    for rule in ({"kind": "at_least", "days": 2}, {"kind": "after_near", "days": 5},
                 {"kind": "market_days", "days": 2}):  # fmt: skip
        assert enrollment.span(rule) is None


def test_the_near_store_reach_is_the_full_sets_own():
    fullset = pytest.importorskip("cherrypick.backtest.fullset")
    for s in src.SOURCES:
        if s.probe.where.endswith("-near-1m.db"):
            assert s.every_expiry == (1, fullset.NEAR_DAYS), s.name
        elif s.probe.where.endswith("-mid-5m.db") and s.since is None:
            # A middle store claims every expiry exactly as far as the plan fetches every trading day.
            daily = fullset.mid_daily_days(s.symbols[0]) if s.symbols else 0
            assert s.every_expiry == ((fullset.MID_DAYS[0], daily) if daily else None), s.name
    # A dated claim picks up the day after the plan's own, so the reach has no gap.
    for sym, ((first, last), _since) in src.MID_EVERY_SINCE.items():
        assert first == fullset.mid_daily_days(sym) + 1
        assert enrollment.every_expiry_days(sym) == last
    assert enrollment.every_expiry_days("QQQ") == fullset.NEAR_DAYS


def test_a_calendar_inside_the_near_stores_reach_is_covered_by_it_whatever_the_weekday():
    """A 2/7 calendar's expiries land on any weekday: the near store holds every listed expiry 1-7 days
    out, so it covers both; coverage is asked with no expiry class, since none names that."""
    arm = _double_calendar(2, 7)
    chains = [n for n in enrollment.needs(arm) if n["field"] in ("chain", "greeks")]
    assert chains and all(n["expiry"] == "all" and n["within"] in (2, 7) for n in chains)
    assert {n["within"] for n in chains if n.get("far")} == {7}
    s = enrollment.suggestion(arm, _full_set_spx(), TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is True and s["licensed"] is True
    assert {n["source"] for n in s["needs"] if n["field"] in ("chain", "greeks")} == {"vendor-near-spx"}
    assert s["windows"] and {w["source"] for w in s["windows"]} == {"vendor-near-spx"}
    assert not enrollment.replays(chains[0], src.by_name("vendor-mid-qqq"))  # claims no every-expiry range


def test_a_rule_that_can_land_past_the_near_store_is_refused_and_says_why():
    """A 14/28 calendar's expiries land on the weekday it enters, which past seven days QQQ's middle
    store holds only on standard weeklies and monthlies: not covered, and the reason says so."""
    arm = _double_calendar(14, 28, symbol="QQQ", exit={"close_before_expiry_min": 85})
    assert not any(n.get("within") for n in enrollment.needs(arm))
    s = enrollment.suggestion(arm, _full_set_spx("QQQ"), TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    reason = enrollment.past_reach(enrollment.every_expiry_days("QQQ"))
    assert s["possible"] is False and chain["why"] == reason and s["windows"] == []
    # A near rule inside the reach beside a far one outside it: the far need alone falls short.
    mixed = enrollment.suggestion(_double_calendar(2, 14, symbol="QQQ"), _full_set_spx("QQQ"), TODAY,
                                 src.coverage, licensed_ok=True)  # fmt: skip
    short = [n for n in mixed["needs"] if not n["covered"]]
    assert mixed["possible"] is False and short and all(n.get("far") for n in short)


def test_a_rule_held_within_the_near_store_is_not_covered_by_the_middle_store_alone():
    days = src.trading_days("2020-01-02", "2026-11-13")
    span = {"first": "2020-01-02", "last": "2026-11-13", "sessions": days}
    inv = {"sources": {"vendor-mid-spx": {"symbols": {"SPX": span}, "store": span}}}
    s = enrollment.suggestion(_double_calendar(2, 7), inv, TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is False


def test_a_rule_held_within_the_near_store_is_offered_no_monthly_alternative():
    """Monthlies are no alternative to a rule that lands within a week, so none is named for it."""
    monthly = {"source": "vendor-mid-spx", "first": "2020-01-02", "through": "2026-11-13"}
    s = enrollment.suggestion(_double_calendar(2, 7), {}, TODAY, _sources(monthly=monthly))
    assert s["possible"] is False and not any("monthly" in n for n in s["needs"])


def test_a_licensed_store_that_stops_short_is_named_as_the_nearest_not_called_missing():
    """The full set ends where it was last fetched: a window past that is not covered, and the reason
    names the licensed store and where it ends rather than saying no store holds the expiry."""
    days = src.trading_days("2020-01-02", "2026-10-30")
    span = {"first": "2020-01-02", "last": "2026-10-30", "sessions": days}
    inv = {"sources": {"vendor-near-spx": {"symbols": {"SPX": span}, "store": span}}}
    s = enrollment.suggestion(_double_calendar(2, 7), inv, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert s["possible"] is False and chain["licensed"] is False and "why" not in chain
    assert chain["nearest"]["source"] == "vendor-near-spx" and chain["nearest"]["last"] == "2026-10-30"
    assert chain["nearest"]["licensed"] is True
    assert [w["end"] for w in s["windows"]] == ["2026-10-30", "2026-10-30"]


def test_a_rule_that_can_land_on_the_same_day_is_not_held_by_the_near_store():
    """The near store starts a day out: a rule that can land on the session's own expiry is not
    `within` it, however near its farthest landing is."""
    for rule in ({"kind": "dte", "days": 0, "tolerance": 2}, {"kind": "between", "min": 0, "max": 5}):
        needs = enrollment.needs(_double_calendar(2, 7, expiry=rule))
        assert not any(n.get("within") for n in needs if not n.get("far"))
        assert all(n.get("within") for n in needs if n.get("far"))  # the far 7-day leg still is
    for rule in ({"kind": "between", "min": 3}, {"kind": "dte"}, {"kind": "dte", "days": True},
                 {"kind": "dte", "days": 2, "tolerance": "1"}):  # fmt: skip
        assert enrollment.span(rule) is None


def test_a_far_leg_inside_the_near_stores_reach_is_held_by_it_beside_a_same_day_near_leg():
    """A same-day near leg reads its chain at one minute; the far leg inside the session at five, and
    within seven days the near store holds it."""
    arm = _double_calendar(0, 5)
    far = [n for n in enrollment.needs(arm) if n.get("far")]
    assert far and all(n.get("within") == 5 for n in far)
    near = next(n for n in enrollment.needs(arm) if n["field"] == "chain" and not n.get("far"))
    assert near["expiry"] == "0dte" and "within" not in near


def test_the_past_seven_days_reason_is_only_for_a_symbol_the_intraday_stores_hold():
    """An underlying no intraday store holds is told none holds it, not to move its expiries."""
    arm = _double_calendar(14, 28, symbol="XYZ", exit={"close_before_expiry_min": 85})
    s = enrollment.suggestion(arm, _full_set_spx(), TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert s["possible"] is False and chain["why"] == enrollment.NO_REPLAY


def test_the_reach_follows_what_the_registry_says_each_store_holds(monkeypatch):
    """Every listed expiry is held as far as the symbol's stores claim it without a gap from a day
    out: the near store's 1-7 alone, a middle store's 8-28 beside it, but not one that leaves a gap."""
    import dataclasses

    assert enrollment.every_expiry_days("SPX") == 36  # the middle store's 8-28, and its dated 29-36
    assert enrollment.every_expiry_days("QQQ") == 7 and enrollment.every_expiry_days("ABC") == 7

    def claim(every):
        out = tuple(
            dataclasses.replace(s, every_expiry=every) if s.name == "vendor-mid-spx" else s
            for s in src.SOURCES
        )
        monkeypatch.setattr(src, "SOURCES", out)

    claim((8, 28))  # as shipped, stated here so the test pins the logic, not the registry
    arm = _double_calendar(14, 28, exit={"close_before_expiry_min": 85})
    needs = [n for n in enrollment.needs(arm) if n["field"] in ("chain", "greeks")]
    assert {n["within"] for n in needs} == {14, 28}
    s = enrollment.suggestion(arm, _full_set_spx(), TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is True
    assert {n["source"] for n in s["needs"] if n["field"] in ("chain", "greeks")} == {"vendor-mid-spx"}
    # The 2/7 still reads the near store: the middle one holds nothing a week out.
    short = enrollment.suggestion(
        _double_calendar(2, 7), _full_set_spx(), TODAY, src.coverage, licensed_ok=True
    )
    assert {n["source"] for n in short["needs"] if n["field"] == "chain"} == {"vendor-near-spx"}
    claim((10, 28))
    assert enrollment.every_expiry_days("SPX") == 7
    claim(None)
    assert enrollment.every_expiry_days("SPX") == 7


def test_a_dated_claim_offers_windows_only_from_its_session():
    """SPX's every expiry 29-36 days out is held only from the session its claim names: a calendar
    whose far leg lands 33 days out is offered windows from then and never before, though the stores
    hold years more, while one held within 28 days keeps the whole span."""
    ((_days, since),) = src.MID_EVERY_SINCE.values()
    doc = _full_set_spx()
    doc["sources"]["vendor-mid-spx-to36"] = doc["sources"]["vendor-mid-spx"]
    far = enrollment.windows(_double_calendar(7, 33), doc, TODAY, src.coverage, licensed_ok=True)
    assert far and min(w["start"] for w in far) == since
    assert "vendor-mid-spx-to36" in {w["source"] for w in far}
    near = enrollment.windows(_double_calendar(14, 28), doc, TODAY, src.coverage, licensed_ok=True)
    assert min(w["start"] for w in near) == "2020-01-02"
    # A part that starts later still holds the window back: the near store's days are walked too.
    late = {**doc["sources"]["vendor-near-spx"]["symbols"]["SPX"], "first": "2026-01-05"}
    doc["sources"]["vendor-near-spx"] = {"symbols": {"SPX": late}, "store": late}
    later = enrollment.windows(_double_calendar(7, 33), doc, TODAY, src.coverage, licensed_ok=True)
    assert later and min(w["start"] for w in later) == "2026-01-05"
    del doc["sources"]["vendor-mid-spx-to36"]  # not inventoried yet: nothing past 28 days is offered
    assert enrollment.windows(_double_calendar(7, 33), doc, TODAY, src.coverage, licensed_ok=True) == []


def test_a_rule_held_past_a_week_needs_the_near_store_as_well_as_the_middle_one(monkeypatch):
    """A 14/28 held to its near expiry walks down through the near store's days too, so both must
    cover a window: the near store stopping early ends every window there, and missing, refuses it."""
    import dataclasses

    out = tuple(
        dataclasses.replace(s, every_expiry=(8, 28)) if s.name == "vendor-mid-spx" else s for s in src.SOURCES
    )
    monkeypatch.setattr(src, "SOURCES", out)  # stated here, so the test holds whatever the registry ships

    def held(**ends):
        doc = {}
        for name, last in ends.items():
            span = {"first": "2020-01-02", "last": last, "sessions": src.trading_days("2020-01-02", last)}
            doc[name] = {"symbols": {"SPX": span}, "store": span}
        return {"sources": doc}

    arm = _double_calendar(14, 28, exit={"close_before_expiry_min": 85})
    early = held(**{"vendor-near-spx": "2026-10-30", "vendor-mid-spx": "2026-11-13"})
    s = enrollment.suggestion(arm, early, TODAY, src.coverage, licensed_ok=True)
    chain = next(n for n in s["needs"] if n["field"] == "chain")
    assert s["possible"] is False and chain["nearest"]["source"] == "vendor-near-spx"
    assert s["windows"] and {w["end"] for w in s["windows"]} == {"2026-10-30"}
    alone = held(**{"vendor-mid-spx": "2026-11-13"})
    s = enrollment.suggestion(arm, alone, TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is False and s["windows"] == []
    both = held(**{"vendor-near-spx": "2026-11-13", "vendor-mid-spx": "2026-11-13"})
    s = enrollment.suggestion(arm, both, TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is True and s["window"][1] == "2026-11-13"
    # A near store a few sessions behind still covers, and the run ends where it stops.
    behind = held(**{"vendor-near-spx": "2026-11-10", "vendor-mid-spx": "2026-11-13"})
    s = enrollment.suggestion(arm, behind, TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is True and s["window"][1] == "2026-11-10"


def _diagonal(near: dict, far: dict, **changes):
    """An SPY poor man's covered call entered inside the session: a far call bought, a near one sold."""
    legs = [
        {"name": "L1", "action": "BTO", "qty": 1, "side": "call", "expiry": "far",
         "strike": {"rule": "delta", "target": 0.75, "match": "nearest"}},
        {"name": "L2", "action": "STO", "qty": 1, "side": "call",
         "strike": {"rule": "delta", "target": 0.30, "match": "nearest"}},
    ]  # fmt: skip
    arm = fresh(
        symbol="SPY",
        expiry=near,
        far_expiry=far,
        entry={"kind": "time", "at": "10:30", "window": 30},
        legs=[arms.internal_leg(g)[0] for g in legs],
        exit={"close_at_dte": 21, "close_before_expiry_min": 60},
    )
    arm.update(changes)
    return arm


NEAR_MONTHLY = {"kind": "between", "min": 35, "max": 70, "prefer": "first", "monthly": True}


def test_the_middle_store_reach_is_the_full_sets_own():
    fullset = pytest.importorskip("cherrypick.backtest.fullset")
    mid = (("weekly", fullset.MID_WEEKLY_DAYS), ("monthly", fullset.MID_DAYS[1]))
    for s in src.SOURCES:
        if s.probe.where.endswith("-mid-5m.db") and s.since is None:
            assert s.reach == mid, s.name
        elif s.probe.where.endswith("-near-1m.db") or s.since is not None:
            assert s.reach == (), s.name  # every expiry it holds, by `every_expiry`


def test_an_expiry_rule_lands_no_further_out_than_its_farthest_day():
    """Monthlies are always listed, so the nearest listed expiry past a day is within a monthly's reach
    of it, whether or not the rule takes only monthlies; N market days fit in 7 days per 4 of them."""
    reach = cal.MONTHLY_REACH
    assert enrollment.farthest({"kind": "between", "min": 150, "max": 240, "monthly": True}) == 240
    assert enrollment.farthest({"kind": "at_least", "days": 45, "monthly": True}) == 45 + reach
    assert enrollment.farthest({"kind": "at_least", "days": 45}) == 45 + reach
    assert enrollment.farthest({"kind": "market_days", "days": 20}) == 35
    assert enrollment.farthest({"kind": "market_days", "days": 5, "tolerance": 2}) == 16
    after = {"kind": "after_near", "days": 120, "monthly": True}
    assert enrollment.farthest(after, NEAR_MONTHLY) == 70 + 120 + reach
    assert enrollment.farthest(after, {"kind": "market_days", "days": 5}) == 14 + 120 + reach
    assert enrollment.farthest(after) is None  # no near rule to start from
    assert enrollment.farthest({"kind": "at_least", "days": 4.5}) is None


def test_market_days_bound_holds_over_the_calendar():
    """The 7-per-4 bound against the trading calendar itself, every start day of two years."""
    from datetime import timedelta

    d = date(2025, 1, 1)
    while d < date(2027, 1, 1):
        for n in (1, 4, 5, 20, 30):
            assert (cal.nth_trading_day(d, n) - d).days <= enrollment.farthest(
                {"kind": "market_days", "days": n}
            )
        d += timedelta(days=1)


def test_a_far_monthly_past_the_middle_stores_reach_is_refused_and_says_why():
    """#1655: a long call 150-240 days out was matched to SPY's middle store, which holds monthlies only
    to 90 days, so a topped-up store read as covering a run that would find no quote for it."""
    arm = _diagonal(
        NEAR_MONTHLY, {"kind": "between", "min": 150, "max": 240, "prefer": "first", "monthly": True}
    )
    far = [n for n in enrollment.needs(arm) if n.get("far")]
    assert far and all(n["farthest"] == 240 for n in far)
    assert not enrollment.replays(far[0], src.by_name("vendor-mid-spy"))
    s = enrollment.suggestion(arm, _full_set_spx("SPY"), TODAY, src.coverage, licensed_ok=True)
    short = [n for n in s["needs"] if not n["covered"]]
    assert s["possible"] is False and short and all(n.get("far") for n in short)
    assert all(n["why"] == enrollment.past_store_reach(n, "SPY") for n in short)
    assert "240 days out" in short[0]["why"] and "only to 90 days" in short[0]["why"]
    assert s["windows"] == []
    near = [n for n in s["needs"] if not n.get("far")]
    assert near and all(n["covered"] and n["source"] == "vendor-mid-spy" for n in near)


def test_a_far_monthly_inside_the_middle_stores_reach_is_covered_by_it():
    arm = _diagonal(
        {"kind": "between", "min": 21, "max": 35, "monthly": True},
        {"kind": "between", "min": 60, "max": 90, "prefer": "first", "monthly": True},
    )
    s = enrollment.suggestion(arm, _full_set_spx("SPY"), TODAY, src.coverage, licensed_ok=True)
    assert s["possible"] is True
    assert {n["source"] for n in s["needs"] if n["field"] in ("chain", "greeks")} == {"vendor-mid-spy"}


def test_a_far_monthly_behind_market_days_is_bounded_by_them():
    """A far monthly after a `market_days` near rule lands within the near rule's bound plus its days
    and a monthly's reach: covered inside the middle store's reach, refused with the day past it."""
    inside = _diagonal(
        {"kind": "market_days", "days": 5}, {"kind": "after_near", "days": 30, "monthly": True}
    )
    far = [n for n in enrollment.needs(inside) if n.get("far")]
    assert far and all(n["farthest"] == 14 + 30 + cal.MONTHLY_REACH for n in far)
    s = enrollment.suggestion(inside, _full_set_spx("SPY"), TODAY, src.coverage, licensed_ok=True)
    assert all(n["covered"] for n in s["needs"] if n.get("far"))
    past = _diagonal({"kind": "market_days", "days": 30}, {"kind": "after_near", "days": 60, "monthly": True})
    s = enrollment.suggestion(past, _full_set_spx("SPY"), TODAY, src.coverage, licensed_ok=True)
    far = [n for n in s["needs"] if n.get("far")]
    assert far and all(not n["covered"] and "151 days out" in n["why"] for n in far)


def test_the_monthly_alternative_to_an_every_expiry_need_keeps_its_farthest_day():
    """The suggestion asks monthlies for an `all` rule past the near store's reach with the need's own
    keys and `expiry` monthly, so the need carries `farthest` and a middle store can answer it."""
    arm = fresh(symbol="SPY", expiry={"kind": "between", "min": 40, "max": 60},
                entry={"kind": "time", "at": "10:30", "window": 5})  # fmt: skip
    chain = next(n for n in enrollment.needs(arm) if n["field"] == "chain")
    assert chain["expiry"] == "all" and chain["farthest"] == 60 and "within" not in chain
    mid = src.by_name("vendor-mid-spy")
    assert enrollment.replays({**chain, "expiry": "monthly"}, mid)
    too_far = fresh(symbol="SPY", expiry={"kind": "between", "min": 40, "max": 120},
                    entry={"kind": "time", "at": "10:30", "window": 5})  # fmt: skip
    far_chain = next(n for n in enrollment.needs(too_far) if n["field"] == "chain")
    assert not enrollment.replays({**far_chain, "expiry": "monthly"}, mid)


def test_a_far_monthly_entered_at_the_close_reads_end_of_day_chains_whatever_its_reach():
    """The end-of-day chains hold every listed expiry: the reach is the intraday stores' alone."""
    arm = _diagonal(NEAR_MONTHLY, {"kind": "between", "min": 150, "max": 240, "monthly": True},
                    entry={"kind": "time", "at": "15:45", "window": 15})  # fmt: skip
    assert not any("farthest" in n for n in enrollment.needs(arm))
    dolt = {"source": "dolt-chains", "first": "2019-02-09", "through": "2026-11-13"}
    assert enrollment.suggestion(arm, {}, TODAY, _sources(monthly=dolt))["possible"] is True

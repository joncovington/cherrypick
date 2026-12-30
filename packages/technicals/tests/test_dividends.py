"""Reconciling Dolt's dividends with tastytrade's -- each rule from a case the vendor's bars exposed."""

from __future__ import annotations

import json

from cherrypick.technicals import dividends, paths, store
from cherrypick.technicals.adjust import Dividend, Split


def _d(*rows):
    return [Dividend(d, a) for d, a in rows]


def test_a_dividend_missing_from_dolt_is_filled_from_tastytrade():
    """CSCO's July 2024 dividend is absent from Dolt."""
    out, disputes = dividends.reconcile(
        _d(("2024-04-03", 0.40)), _d(("2024-04-03", 0.40), ("2024-07-05", 0.40))
    )
    assert [x.ex_date for x in out] == ["2024-04-03", "2024-07-05"] and disputes == []


def test_a_zero_in_dolt_does_not_hide_tastytrades_amount():
    """BAP's September 2024 dividend is 0.0 in Dolt and 2.9167 at tastytrade."""
    out, _ = dividends.reconcile(_d(("2024-09-23", 0.0)), _d(("2024-09-23", 2.9167)))
    assert out == [Dividend("2024-09-23", 2.9167)]


def test_the_same_dividend_a_day_apart_is_one_event_not_two():
    """AU's March 2024 dividend: the 13th in Dolt, the 14th at tastytrade."""
    out, _ = dividends.reconcile(_d(("2024-03-13", 0.19)), _d(("2024-03-14", 0.19)))
    assert out == [Dividend("2024-03-14", 0.19)]


def test_a_modest_disagreement_takes_tastytrades_amount():
    """CHT 2026: 1.653 in Dolt, 1.611 at tastytrade; the vendor's bars followed tastytrade."""
    out, disputes = dividends.reconcile(_d(("2026-07-09", 1.65252)), _d(("2026-07-09", 1.611233)))
    assert out == [Dividend("2026-07-09", 1.611233)] and disputes == []


def test_a_gross_outlier_on_either_side_loses_to_the_names_usual_payout():
    """BAP pays ~10 a year: Dolt's 0.939 (2024) and tastytrade's 50.00 (2026) are both errors."""
    dolt = _d(("2024-05-17", 0.939), ("2025-05-19", 10.84), ("2026-05-18", 14.478))
    tasty = _d(("2024-05-17", 9.2875), ("2025-05-19", 11.0111), ("2026-05-18", 50.0))
    out, disputes = dividends.reconcile(dolt, tasty)
    assert {x.ex_date: x.amount for x in out} == {
        "2024-05-17": 9.2875,
        "2025-05-19": 11.0111,
        "2026-05-18": 14.478,
    }
    assert [(x["ex_date"], x["chose"]) for x in disputes] == [
        ("2024-05-17", "tastytrade"),
        ("2026-05-18", "dolt"),
    ]


def test_a_split_adjusted_amount_dolt_confirms_is_restated_on_its_own_basis():
    """BKNG 2024: 0.35 at tastytrade, 8.75 in Dolt, the 2026 25-for-1 between them."""
    split = [Split("2026-04-06", 25.0, 1.0)]
    out, disputes = dividends.reconcile(_d(("2024-03-07", 8.75)), _d(("2024-03-07", 0.35)), split)
    assert [(x.ex_date, round(x.amount, 6)) for x in out] == [("2024-03-07", 8.75)] and disputes == []


def test_an_amount_dolt_does_not_confirm_keeps_its_basis():
    """A sector fund's pre-split distribution is on its own basis at tastytrade: nothing restates
    it, whether Dolt agrees with it as stated or has no entry at all."""
    split = [Split("2025-12-05", 2.0, 1.0)]
    same, _ = dividends.reconcile(_d(("2024-03-18", 0.34)), _d(("2024-03-18", 0.34)), split)
    alone, _ = dividends.reconcile([], _d(("2024-03-18", 0.34)), split)
    assert same == alone == [Dividend("2024-03-18", 0.34)]


def test_a_split_before_the_dividend_restates_nothing():
    split = [Split("2020-08-31", 4.0, 1.0)]
    out, _ = dividends.reconcile(_d(("2024-05-10", 0.25)), _d(("2024-05-10", 0.25)), split)
    assert out == [Dividend("2024-05-10", 0.25)]


def test_an_exact_repeat_inside_one_source_is_one_event():
    """Tastytrade lists EWZ's 2025-12-30 distribution twice."""
    tasty = _d(("2025-12-16", 1.026785), ("2025-12-30", 0.106184), ("2025-12-30", 0.106184))
    out, _ = dividends.reconcile(_d(("2025-12-16", 1.02678), ("2025-12-30", 0.10618)), tasty)
    assert [x.ex_date for x in out] == ["2025-12-16", "2025-12-30"]


def test_a_disputes_usual_payout_is_read_from_nearby_years():
    """BAP: decades of small payouts put its all-history median near 1.5, which picked Dolt's
    0.939 over tastytrade's 9.2875 in 2024; the payouts around it are ~10."""
    old = [(f"{y}-05-15", 1.5) for y in range(2000, 2020)]
    dolt = _d(*old, ("2024-05-17", 0.939), ("2025-05-19", 10.84))
    tasty = _d(*old, ("2024-05-17", 9.2875), ("2025-05-19", 11.0111))
    out, disputes = dividends.reconcile(dolt, tasty)
    assert {x.ex_date: x.amount for x in out}["2024-05-17"] == 9.2875
    assert [(x["ex_date"], x["chose"]) for x in disputes] == [("2024-05-17", "tastytrade")]


def test_yahoo_keeps_a_special_payout_the_usual_one_would_beat():
    """CME 2026-03-10: tastytrade's 7.45 is the annual variable dividend with the regular 1.30, and
    Yahoo states it; without Yahoo the usual 1.25-1.30 wins."""
    dolt = _d(("2025-12-12", 1.25), ("2026-03-10", 1.30), ("2026-06-09", 1.30))
    tasty = _d(("2025-12-12", 1.25), ("2026-03-10", 7.45), ("2026-06-09", 1.30))
    out, disputes = dividends.reconcile(dolt, tasty, [], _d(("2026-03-10", 7.45)))
    assert {x.ex_date: x.amount for x in out}["2026-03-10"] == 7.45
    assert [(x["chose"], x.get("by")) for x in disputes] == [("tastytrade", "yahoo")]
    alone, _ = dividends.reconcile(dolt, tasty)
    assert {x.ex_date: x.amount for x in alone}["2026-03-10"] == 1.30


def test_yahoo_decides_a_disagreement_inside_the_outlier_band():
    """HON: tastytrade states twice Dolt's 1.19; Yahoo's 1.19 decides, where rule 3 kept 2.38."""
    out, disputes = dividends.reconcile(
        _d(("2025-11-14", 1.19)), _d(("2025-11-14", 2.38)), [], _d(("2025-11-14", 1.19))
    )
    assert out == [Dividend("2025-11-14", 1.19)] and disputes[0]["chose"] == "dolt"


def test_yahoo_does_not_touch_a_modest_disagreement():
    """CHT: Yahoo's 1.653 is Dolt's, but a gap under THIRD_RATIO is a currency conversion and stays
    tastytrade's, as the vendor's bars had it."""
    out, disputes = dividends.reconcile(
        _d(("2026-07-09", 1.65252)), _d(("2026-07-09", 1.611233)), [], _d(("2026-07-09", 1.653))
    )
    assert out == [Dividend("2026-07-09", 1.611233)] and disputes == []


def test_yahoo_matching_neither_side_leaves_the_old_rules():
    dolt = _d(("2024-05-17", 0.939), ("2025-05-19", 10.84))
    tasty = _d(("2024-05-17", 9.2875), ("2025-05-19", 11.0111))
    with_yahoo, _ = dividends.reconcile(dolt, tasty, [], _d(("2024-05-17", 5.0)))
    assert with_yahoo == dividends.reconcile(dolt, tasty)[0]


def test_one_payout_listed_in_parts_is_one_event():
    """GFI 2026-03-13: tastytrade's 0.28211 and 1.159787 are Dolt's 1.44189, paid once."""
    tasty = _d(("2026-03-13", 0.28211), ("2026-03-13", 1.159787))
    out, _ = dividends.reconcile(_d(("2026-03-13", 1.44189)), tasty, [], _d(("2026-03-13", 1.442)))
    assert [(x.ex_date, round(x.amount, 5)) for x in out] == [("2026-03-13", 1.44190)]


def test_parts_that_do_not_sum_to_the_other_source_stay_apart():
    """AMKR 2024-12-04: one of tastytrade's two entries is Dolt's whole amount."""
    tasty = _d(("2024-12-04", 0.08269), ("2024-12-04", 0.40546))
    assert dividends.merge_parts(tasty, _d(("2024-12-04", 0.08269))) == tasty


def test_yahoo_matching_one_same_day_entry_and_not_the_sum_drops_the_other():
    """EWZ 2026-12-15: the fund declared one 0.968988; tastytrade also lists Dolt's 0.17318."""
    tasty = _d(("2026-12-15", 0.173183), ("2026-12-15", 0.968988))
    dolt = _d(("2026-12-15", 0.17318))
    out, disputes = dividends.reconcile(dolt, tasty, [], _d(("2026-12-15", 0.969)))
    assert out == [Dividend("2026-12-15", 0.968988)]
    assert [(x["chose"], x["by"]) for x in disputes] == [("tastytrade", "yahoo")]


def test_yahoo_matching_the_sum_keeps_every_same_day_entry():
    """WRB 2026-12-14: a special 1.00 beside the regular 0.10, and Yahoo states 1.10. A part small
    enough to leave both the sum and the other part near Yahoo's amount is kept too."""
    tasty = _d(("2026-12-14", 0.1), ("2026-12-14", 1.0))
    out, _ = dividends.reconcile(_d(("2026-12-14", 1.0)), tasty, [], _d(("2026-12-14", 1.1)))
    assert sorted(x.amount for x in out) == [0.1, 1.0]
    small = _d(("2026-12-14", 0.04), ("2026-12-14", 1.0))
    assert dividends.drop_ruled_out(small, _d(("2026-12-14", 1.04))) == small


def test_same_day_entries_stay_when_yahoo_has_no_event_or_matches_none():
    tasty = _d(("2026-12-15", 0.173183), ("2026-12-15", 0.968988))
    dolt = _d(("2026-12-15", 0.17318))
    for third in ([], _d(("2026-12-15", 0.5))):
        out, _ = dividends.reconcile(dolt, tasty, [], third)
        assert sorted(x.amount for x in out) == [0.173183, 0.968988]


def test_one_payout_dolt_lists_on_two_dates_is_applied_once():
    """GRMN's 2017-12-14 (Dolt also has the 13th) and TTE's 2026-06-30 (Dolt also has 07-01)."""
    for repeat, ex in (("2017-12-13", "2017-12-14"), ("2026-07-01", "2026-06-30")):
        out, disputes = dividends.reconcile(_d((repeat, 0.51), (ex, 0.51)), _d((ex, 0.51)))
        assert out == [Dividend(ex, 0.51)] and disputes == []


def test_a_repeat_of_the_dolt_amount_the_pair_did_not_take_is_dropped_too():
    """BBD 2016-03-02: Dolt states 0.005 on two days, tastytrade 0.0025 once."""
    dolt = _d(("2016-03-02", 0.005), ("2016-03-03", 0.005))
    assert dividends.reconcile(dolt, _d(("2016-03-02", 0.0025)))[0] == [Dividend("2016-03-02", 0.0025)]


def test_a_second_dolt_amount_nothing_repeats_is_kept():
    """UBS 2020-05-05: 0.3521, and Dolt's 0.73 a day later. Unclear, so left as it was."""
    dolt = _d(("2020-05-05", 0.3521), ("2020-05-06", 0.73))
    out, _ = dividends.reconcile(dolt, _d(("2020-05-05", 0.3521)))
    assert [x.amount for x in out] == [0.3521, 0.73]


def test_two_real_payouts_days_apart_in_both_sources_both_stay():
    rows = _d(("2020-05-05", 0.2), ("2020-05-07", 0.2))
    assert dividends.reconcile(rows, rows)[0] == rows


def test_a_repeat_only_dolt_lists_is_left_alone():
    """With no tastytrade event to say there was one payout, nothing is dropped."""
    rows = _d(("2020-05-05", 0.2), ("2020-05-07", 0.2))
    assert dividends.reconcile(rows, [])[0] == rows


def test_an_event_pairs_with_the_closest_amount_not_the_first():
    """PPG 1988-05-04: tastytrade's 0.0125 took Dolt's 0.075, and its own 0.075 was applied beside it."""
    tasty = _d(("1988-05-04", 0.0125), ("1988-05-04", 0.075))
    out, disputes = dividends.reconcile(_d(("1988-05-04", 0.075)), tasty)
    assert sorted(x.amount for x in out) == [0.0125, 0.075] and disputes == []


def test_one_payout_stated_twice_at_two_precisions_is_one_event():
    """EMBJ 2006-06-23, which Dolt lacks; PBR 2006-11-01, where Dolt states about the one amount."""
    embj = _d(("2006-06-23", 0.279171), ("2006-06-23", 0.2792))
    assert dividends.reconcile([], embj)[0] == [Dividend("2006-06-23", 0.279171)]
    pbr = _d(("2006-11-01", 0.4686), ("2006-11-01", 0.468604))
    assert dividends.reconcile(_d(("2006-11-01", 0.4675)), pbr)[0] == [Dividend("2006-11-01", 0.468604)]


def test_two_near_equal_payouts_the_other_source_states_as_one_larger_amount_both_stay():
    """BBD 2006-06-29: two share-class payouts, one of which happens to be the other rounded."""
    bbd = _d(("2006-06-29", 0.00161), ("2006-06-29", 0.001611669))
    assert len(dividends.reconcile(_d(("2006-06-29", 0.00403)), bbd)[0]) == 2


def test_near_equal_payouts_neither_a_rounding_of_the_other_both_stay():
    """EMBJ 2012-06-26, which Dolt lacks: unclear, so left as it was."""
    bbd = _d(("2012-06-26", 0.176539), ("2012-06-26", 0.176773))
    assert len(dividends.reconcile([], bbd)[0]) == 2


def test_parts_on_todays_share_basis_are_restated_by_their_sum():
    """TPL 2022-06-07: Dolt's 23.00 is tastytrade's 0.3333 and 2.2222 before two later 3-for-1s."""
    splits = [Split("2024-03-27", 3, 1), Split("2025-12-23", 3, 1)]
    tasty = _d(("2022-06-07", 3 / 9), ("2022-06-07", 20 / 9))
    out, disputes = dividends.reconcile(_d(("2022-06-07", 23.0)), tasty, splits)
    assert [round(x.amount, 6) for x in out] == [23.0] and disputes == []


def test_parts_whose_restated_sum_dolt_does_not_state_keep_their_amounts():
    splits = [Split("2024-03-27", 3, 1)]
    tasty = _d(("2022-06-07", 0.3), ("2022-06-07", 0.5))
    assert dividends.own_basis(_d(("2022-06-07", 9.0)), tasty, splits) == tasty


def test_the_store_breaks_ties_with_yahoo_on_its_own_dates_basis():
    """Yahoo states HON's 1.19 as 1.248, restated through the 2026-06-29 spin-off it lists as a
    1907:2000 split; the store puts it back on its own date's basis before comparing."""
    from cherrypick.technicals import adjust_check

    conn = store.connect()
    store.upsert_dividends(conn, [("HON", "2025-11-14", 1.19)])
    path = paths.tastytrade_dividends()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"symbols": {"HON": {"fetched_at": "x", "dividends": [["2025-11-14", 2.38]]}}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    y = adjust_check.connect_yahoo()
    y.execute(
        "INSERT INTO series (symbol, fetched_at, fetched_on, dividends, splits) VALUES (?, ?, ?, ?, ?)",
        (
            "HON",
            "x",
            "2026-10-27",
            json.dumps([["2025-11-14", 1.248034]]),
            json.dumps([["2026-06-29", 1907, 2000]]),
        ),
    )
    y.commit()
    y.close()
    assert [round(x.amount, 4) for x in store.yahoo_dividends("HON")] == [1.19]
    assert store.dividends(conn, "HON")[0] == [Dividend("2025-11-14", 1.19)]


def test_an_excluded_name_gets_no_yahoo_tiebreak(monkeypatch):
    monkeypatch.setattr(store, "yahoo_dividends", lambda s: _d(("2026-04-24", 0.124)))
    conn = store.connect()
    store.upsert_dividends(conn, [("PBR", "2026-04-24", 0.12409)])
    path = paths.tastytrade_dividends()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"symbols": {"PBR": {"fetched_at": "x", "dividends": [["2026-04-24", 0.26031]]}}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert "PBR" in dividends.THIRD_EXCLUDED
    assert store.dividends(conn, "PBR")[0] == [Dividend("2026-04-24", 0.26031)]


def test_the_store_restates_by_the_symbols_own_splits():
    conn = store.connect()
    store.upsert_bars(
        conn,
        [
            ("AAA", "2024-03-06", 100.0, 100.0, 100.0, 100.0, 1.0),
            ("AAA", "2024-03-07", 98.0, 98.0, 98.0, 98.0, 1.0),
        ],
    )
    store.upsert_splits(conn, [("AAA", "2026-04-06", 25.0, 1.0)])
    store.upsert_dividends(conn, [("AAA", "2024-03-07", 8.75)])
    path = paths.tastytrade_dividends()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"symbols": {"AAA": {"fetched_at": "x", "dividends": [["2024-03-07", 0.35]]}}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert [round(x.amount, 6) for x in store.dividends(conn, "AAA")[0]] == [8.75]


def test_without_a_tastytrade_file_dolt_alone_decides():
    conn = store.connect()
    store.upsert_dividends(conn, [("AAA", "2024-04-03", 0.4)])
    assert store.dividends(conn, "AAA")[0] == [Dividend("2024-04-03", 0.4)]


def test_the_store_reads_the_fetched_file():
    conn = store.connect()
    store.upsert_dividends(conn, [("AAA", "2024-04-03", 0.4)])
    path = paths.tastytrade_dividends()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"symbols": {"AAA": {"fetched_at": "x", "dividends": [["2024-04-03", 0.4], ["2024-07-05", 0.4]]}}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert [x.ex_date for x in store.dividends(conn, "AAA")[0]] == ["2024-04-03", "2024-07-05"]

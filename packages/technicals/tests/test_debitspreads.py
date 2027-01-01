"""The debit-spread list (debitspreads.py): the direction, the IV-rank gate, the long leg, the width
ladder and its reward floor, and the drops.

Chains are priced by the model itself, so every IV solves back and every delta is exact; each test
breaks one thing a row depends on and checks the row follows.
"""

from __future__ import annotations

import json

import pytest
from cherrypick.core import bs, fees, incomerules

from cherrypick.technicals import debitspreads, incomelists, paths, store

SESSION = "2026-10-20"
EXPIRY, DTE = "2026-11-20", 31
BARS = {"min_bid": 0.05, "min_open_interest": 100, "max_spread_pct": 0.25, "max_spread_abs": 0.10}
LONG = [{"setup": "pullback", "side": "P", "date": "2026-10-19", "ago": 0}]
SHORT = [{"setup": "reversion-short", "side": "C", "date": "2026-10-16", "ago": 1}]
LIST = "debit-spreads"


def _chain(spot=100.0, iv=0.30, width=0.04, strikes=range(60, 141), **over):
    out = []
    for k in strikes:
        for right in "PC":
            if (right == "P" and k >= spot) or (right == "C" and k <= spot):
                continue
            mid = bs.price(spot, float(k), DTE / 365.0, iv, right, incomerules.RATE)
            if mid < 0.02:
                continue
            quote = {
                "strike": float(k),
                "right": right,
                "option": f"X{right}{k}",
                "bid": round(max(0.0, mid - width / 2), 4),
                "ask": round(mid + width / 2, 4),
                "open_interest": 500,
                "volume": 20,
                "passes": True,
            }
            out.append({**quote, **over})
    return out


def _entry(chain=None, **over):
    e = {
        "spot": 100.0,
        "options": [],
        "earnings_date": None,
        "ex_dividend_date": "2026-11-02",
        "iv_index": 0.3,
        "hv_30": 25.0,
        "cs": {"expiry": EXPIRY, "dte": DTE, "options": _chain() if chain is None else chain},
    }
    return {**e, **over}


def _rank(value=10.0):
    return {"date": "2026-10-19", "iv": 0.3, "iv_rank": value, "source": "dolt"}


def _build(symbols, signals, ranks=None, session=SESSION, **kw):
    doc = {"session": session, "taken_at": "t", "complete": True, "bars": BARS, "symbols": symbols}
    ranks = {s: _rank() for s in symbols} if ranks is None else ranks
    return incomelists.build_lists(doc, signals=signals, iv_ranks=ranks, **kw)


def _row(entry=None, signals=LONG, **kw):
    (row,) = _build({"AAA": entry or _entry()}, {"AAA": signals}, **kw)["lists"][LIST]
    return row


def _drops(entry=None, signals=LONG, **kw):
    built = _build({"AAA": entry or _entry()}, {"AAA": signals}, **kw)
    assert built["lists"][LIST] == []
    return built["dropped"][LIST]


# --- direction -----------------------------------------------------------------------------------


def test_a_long_setup_buys_a_call_spread_and_a_short_setup_a_put_spread():
    call, put = _row(), _row(signals=SHORT)
    assert (call["spread"], put["spread"]) == ("call", "put")
    assert call["long"]["strike"] > 100.0 and all(
        w["short"]["strike"] > call["long"]["strike"] for w in call["widths"]
    )
    assert put["long"]["strike"] < 100.0 and all(
        w["short"]["strike"] < put["long"]["strike"] for w in put["widths"]
    )
    assert call["setups"] == ["pullback"] and put["setups"] == ["reversion-short"]
    assert not call["conflict"]
    # The credit-spread list's side would contradict the row's own, so it is not carried.
    assert call["signals"] == [{"setup": "pullback", "date": "2026-10-19", "ago": 0}]


def test_a_name_signalling_both_sides_gets_both_rows_marked_and_rows_are_by_symbol():
    rows = _build({"BBB": _entry(), "AAA": _entry()}, {"AAA": LONG + SHORT, "BBB": LONG})["lists"][LIST]
    assert [(r["symbol"], r["spread"], r["conflict"]) for r in rows] == [
        ("AAA", "call", True),
        ("AAA", "put", True),
        ("BBB", "call", False),
    ]


# --- the IV-rank gate ----------------------------------------------------------------------------


def test_only_a_rank_under_the_edge_is_a_row():
    edge = debitspreads.IV_RANK_MAX
    row = _row(ranks={"AAA": _rank(edge - 0.1)})
    assert (row["iv_rank"], row["iv_rank_source"], row["iv_rank_date"]) == (edge - 0.1, "dolt", "2026-10-19")
    assert _drops(ranks={"AAA": _rank(edge)}) == {f"IV rank {edge:g} or over": 1}
    assert _drops(ranks={}) == {"no IV rank": 1}


# --- the long leg and the ladder -----------------------------------------------------------------


@pytest.mark.parametrize("signals", [LONG, SHORT])
def test_the_long_is_nearest_its_delta_and_every_rung_adds_up(signals):
    row = _row(signals=signals)
    assert abs(abs(row["long"]["delta"]) - debitspreads.LONG_DELTA) <= incomerules.DELTA_TOLERANCE
    assert [w["width"] for w in row["widths"]] == sorted(w["width"] for w in row["widths"])
    assert len(row["widths"]) > 3
    sign = 1 if row["spread"] == "call" else -1
    for w in row["widths"]:
        assert w["debit"] > 0 and w["debit_mid"] < w["debit"] < w["debit_natural"]
        assert w["width"] == pytest.approx(w["max_profit"] + w["debit"])
        assert w["max_loss"] == pytest.approx(w["debit"] * 100)
        assert w["max_profit_dollars"] == pytest.approx(w["max_profit"] * 100)
        assert w["reward_risk"] == pytest.approx(w["max_profit"] / w["debit"], abs=1e-3)
        assert w["breakeven"] == pytest.approx(row["long"]["strike"] + sign * w["debit"])


@pytest.mark.parametrize("signals", [LONG, SHORT])
def test_a_widths_trade_is_the_contract_after_its_opening_fee(signals):
    row = _row(signals=signals)
    fee = fees.ic_open_fee("AAA", 1, legs=2, sell_legs=1)
    sign = 1 if row["spread"] == "call" else -1
    assert fee > 0
    for w in row["widths"]:
        t = w["trade"]
        assert t["fee_open"] == fee
        assert t["cost"] == pytest.approx(w["max_loss"] + fee, abs=0.006)
        assert t["cost"] + t["max_profit"] == pytest.approx(w["width"] * 100)
        assert t["profit_per_dollar"] == pytest.approx(t["max_profit"] / t["cost"], abs=0.006)
        # At its breakeven the long is worth exactly what was paid, fee included.
        worth = sign * (t["breakeven"] - row["long"]["strike"]) * 100
        assert worth == pytest.approx(t["cost"], abs=0.006)
        assert t["move"] == pytest.approx(sign * (t["breakeven"] / row["spot"] - 1), abs=1e-4)
        assert t["move"] > 0
    # The further the strike sold, the less likely the share ends past it.
    past = [w["trade"]["prob_past"] for w in row["widths"]]
    assert past == sorted(past, reverse=True) and 0.1 < past[-1] < past[0] < 0.5


def test_the_reward_floor_reads_the_debit_before_the_fee(monkeypatch):
    first = _row()["widths"][0]
    after = first["trade"]["max_profit"] / first["trade"]["cost"]
    assert after < first["reward_risk"]
    monkeypatch.setattr(debitspreads, "MIN_REWARD", (after + first["reward_risk"]) / 2)
    assert _row()["widths"][0]["width"] == first["width"]


def test_a_width_paying_less_than_the_reward_floor_is_no_rung(monkeypatch):
    before = _row()["widths"]
    floor = before[2]["reward_risk"] + 1e-3
    monkeypatch.setattr(debitspreads, "MIN_REWARD", floor)
    after = _row()["widths"]
    assert after == [w for w in before if w["max_profit"] >= floor * w["debit"]]
    assert 0 < len(after) < len(before)
    monkeypatch.setattr(debitspreads, "MIN_REWARD", 1000.0)
    assert _drops() == {"no width pays the reward floor": 1}


def _shorts(chain=None, signals=LONG):
    return [abs(w["short"]["delta"]) for w in _row(_entry(chain), signals=signals)["widths"]]


@pytest.mark.parametrize("signals", [LONG, SHORT])
def test_the_ladder_ends_at_the_short_nearest_its_delta(signals):
    right = "C" if signals is LONG else "P"
    row = _row(signals=signals)
    from cherrypick.technicals.incomelists import nearest, priced

    want = nearest(priced(_chain(), 100.0, DTE), right, debitspreads.SHORT_DELTA, 100.0)
    assert row["widths"][-1]["short"]["strike"] == want["strike"]
    assert min(_shorts(signals=signals)) >= debitspreads.SHORT_DELTA - incomerules.DELTA_TOLERANCE


def test_a_short_far_under_its_delta_is_no_rung_even_when_it_is_the_nearest_listed():
    full = [k for k in range(60, 141)]
    row = _row()
    long = row["long"]["strike"]
    # Only far strikes listed beyond the long: the nearest to 0.25 delta is well under it.
    coarse = _chain(strikes=[k for k in full if k <= long or k >= long + 12])
    assert _drops(_entry(coarse)) == {"no short near 0.25 delta or over": 1}


def test_no_rung_is_dropped_for_its_dollar_size():
    # A $1,000 stock: every rung costs far more than a small account could pay, and all are written.
    chain = _chain(spot=1000.0, strikes=range(700, 1301, 20))
    row = _row(_entry(chain, spot=1000.0))
    assert row["widths"][-1]["max_loss"] > 1000


def test_no_long_near_its_delta_is_no_row():
    assert _drops(_entry(_chain(strikes=range(115, 141)))) == {"no long within the delta tolerance": 1}
    assert _drops(_entry([])) == {"no priced option out of the money": 1}


def test_a_row_needs_one_width_that_passes_the_leg_bars():
    assert _drops(_entry(_chain(open_interest=1))) == {"no width passes the leg bars": 1}
    chain = _chain()
    thin = _row()["widths"][0]["short"]["strike"]
    for o in chain:
        if o["strike"] == thin and o["right"] == "C":
            o["open_interest"] = 1
    widths = _row(_entry(chain))["widths"]
    assert widths[0]["passes"] is False and widths[1]["passes"] is True


# --- what the row carries ------------------------------------------------------------------------


def test_earnings_in_the_trade_is_flagged_and_never_dropped():
    assert _row(_entry(earnings_date="2026-11-10"))["earnings"] == "in-trade"
    assert _row(_entry(earnings_date=EXPIRY))["earnings"] == "in-trade"
    assert _row(_entry(earnings_date="2026-11-21"))["earnings"] == "clear"
    assert _row()["earnings"] == "unknown"


def test_the_row_carries_its_context():
    call, put = _row(), _row(signals=SHORT)
    assert (call["iv_index"], call["hv_30"]) == (0.3, 0.25)  # both fractions
    assert (call["expiry"], call["dte"], call["window"]) == (EXPIRY, DTE, "30-45")
    assert (call["ex_dividend"], call["ex_dividend_date"]) == ("in-trade", "2026-11-02")
    assert (put["ex_dividend"], put["ex_dividend_date"]) == (None, None)
    assert call["fair_state"] == "unbuilt"
    wide = _entry()
    wide["cs"]["window"] = "28-63"
    assert _row(wide)["window"] == "28-63"


# --- no list, no row -----------------------------------------------------------------------------


def test_no_store_or_no_cs_block_is_no_list():
    doc = {"session": SESSION, "bars": BARS, "symbols": {"AAA": _entry()}}
    assert LIST not in incomelists.build_lists(doc)["lists"]
    old = _entry()
    del old["cs"]
    assert LIST not in _build({"AAA": old}, {"AAA": LONG})["lists"]


def test_each_name_without_a_row_is_counted_under_its_own_reason():
    assert _drops(signals=[]) == {"no fresh setup entry": 1}
    assert _drops(_entry(cs=None)) == {"no 30-45 or 28-63 day monthly": 1}
    assert _drops(allowed=set()) == {"not tradable by the liquidity verdict": 1}
    assert _drops(_entry(error="x")) == {"no chain": 1}


def test_half_day_builds_no_rows():
    assert _drops(session="2026-11-27") == {"half-day session": 1}  # closes at 13:00


# --- the build -----------------------------------------------------------------------------------


def test_the_ranks_are_read_as_of_the_session_from_the_nightly_store(tmp_path, monkeypatch):
    # The history store has the schema but Dolt's IV is landed in the nightly one only.
    monkeypatch.setattr(paths, "history_db", lambda: tmp_path / "h.db")
    monkeypatch.setattr(paths, "eod_db", lambda: tmp_path / "e.db")
    monkeypatch.setattr(paths, "tastytrade_iv_rank", lambda: tmp_path / "none.json")
    assert incomelists.iv_ranks(["AAA"], SESSION) is None
    store.connect(tmp_path / "h.db").close()
    conn = store.connect(tmp_path / "e.db")
    for day, iv in (("2026-10-19", 0.22), ("2026-10-21", 0.38)):
        conn.execute(
            "INSERT INTO iv (symbol, date, iv, iv_year_high, iv_year_low) VALUES (?, ?, ?, ?, ?)",
            ("AAA", day, iv, 0.4, 0.2),
        )
    conn.commit()
    conn.close()
    got = incomelists.iv_ranks(["AAA", "BBB"], SESSION)
    assert set(got) == {"AAA"}
    assert (got["AAA"]["date"], got["AAA"]["iv_rank"]) == ("2026-10-19", 10.0)


def test_the_file_states_the_rule(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.setattr(incomelists, "setup_signals", lambda names, session: {"AAA": LONG})
    monkeypatch.setattr(incomelists, "iv_ranks", lambda names, session: {"AAA": _rank()})
    from cherrypick.technicals import liquidity

    monkeypatch.setattr(liquidity, "tradable_names", lambda: {"AAA"})
    monkeypatch.setattr(liquidity, "reference_tradable", lambda: set())
    source = tmp_path / f"{SESSION}.json"
    source.write_text(
        json.dumps({"session": SESSION, "bars": BARS, "symbols": {"AAA": _entry()}}), encoding="utf-8"
    )
    done = incomelists.build(source=source)
    out = json.loads(open(done["file"], encoding="utf-8").read())
    rule = out["rule"]["debit_spreads"]
    assert out["version"] == incomelists.LIST_VERSION and done["rows"][LIST] == 1
    assert (rule["iv_rank_max"], rule["long_delta"], rule["min_reward"]) == (20, 0.45, 1.0)
    assert rule["short_delta"] == 0.25
    assert "item 17" in rule["tested"] and "item 172" in rule["tested"]

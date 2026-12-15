"""The full set's planner (`fullset`), its stores and its script (`scripts/fetch_full_set.py`)."""

from __future__ import annotations

import ast
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from cherrypick.backtest import fullset, intradayfetch, store, stores

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_full_set.py"


def _script():
    spec = importlib.util.spec_from_file_location("fetch_full_set", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_weekly_expiry_moves_off_a_holiday():
    assert fullset.weekly_expiry(date(2020, 4, 10)) == date(2020, 4, 9)  # Good Friday
    assert fullset.weekly_expiry(date(2020, 4, 17)) == date(2020, 4, 17)


def test_monthlies_are_third_fridays():
    assert fullset.monthlies(date(2020, 1, 1), date(2020, 3, 31)) == [
        date(2020, 1, 17), date(2020, 2, 21), date(2020, 3, 20)]  # fmt: skip


def test_near_requests_are_trading_days_one_to_seven_out():
    doc = fullset.near_requests("SPX", "2020-01-06", "2020-01-06")
    assert doc["store"] == "SPX-near-1m.db"
    exps = [r["expiration"] for r in doc["requests"]]
    assert exps == ["2020-01-07", "2020-01-08", "2020-01-09", "2020-01-10", "2020-01-13"]
    r = doc["requests"][0]
    assert (r["symbol"], r["start"], r["end"], r["interval"]) == ("SPXW", "09:30", "16:00", "1m")
    assert r["strike_range"] == fullset.SPEC["SPX"]["near_strikes"]


def test_near_window_ends_at_an_early_close():
    doc = fullset.near_requests("SPY", "2020-11-27", "2020-11-27")  # day after Thanksgiving
    assert {r["end"] for r in doc["requests"]} == {"13:00"}


def test_mid_expiries_hold_monthlies_to_90_and_weeklies_to_45():
    day = date(2020, 1, 6)
    exps = fullset.mid_expiries(day)
    assert all(8 <= (e - day).days <= 90 for e in exps)
    assert all((e - day).days <= 45 or e in fullset.monthlies(day, e) for e in exps)
    assert date(2020, 3, 20) in exps and date(2020, 2, 28) not in exps


def test_paths_stay_inside_the_span():
    doc = fullset.path_requests("2020-01-01", "2020-06-30")
    assert doc["requests"]
    for r in doc["requests"]:
        assert "2020-01-01" <= r["start"] <= r["through"] <= "2020-06-30"
        assert r["through"] <= r["expiration"] or r["through"] == "2020-06-30"
    roots = {r["symbol"] for r in doc["requests"]}
    assert {"SPXW", "SPX", "TLT"} <= roots


def test_plan_names_every_file_the_chain_reads():
    files = fullset.plan("2020-01-02", "2020-01-03")
    chain = _chain()
    read = {Path(s["task_args"].get("requests") or s["task_args"].get("plan", "")).name
            for s in chain if "task_args" in s} - {""}  # fmt: skip
    assert read == set(files)


def _chain() -> list[dict]:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "CHAIN")
    return list(ast.literal_eval(node.value))


def test_chain_covers_every_underlying_in_order():
    steps = [s["step"] for s in _chain()]
    for part in ("zero", "near", "mid"):
        assert [s.split("-", 1)[1] for s in steps if s.startswith(part + "-")] == [
            sym.lower() for sym in fullset.SYMBOLS
        ]
    assert steps[0] == "probe"
    zero = [s for s in _chain() if s["kind"] == "fetch-sessions"]
    assert {s["task_args"]["from"] for s in zero} == {fullset.START}
    assert {s["task_args"]["store_tag"] for s in zero} == {"full"}


def test_the_chain_ends_with_the_kept_stock_minutes_through_the_last_session():
    from cherrypick.backtest import stockfetch

    last = _chain()[-1]
    assert (last["step"], last["kind"]) == ("stock-minutes", "fetch-stock-minutes")
    assert last["task_args"] == {
        "symbols": list(fullset.STOCK_SYMBOLS),
        "from": stockfetch.HISTORY_FROM,
        "to": "{last_session}",
        "workers": 2,
    }
    assert not last.get("once") and not last.get("repeat")


def test_full_tag_starts_where_the_set_does():
    assert store.TAGS["full"]["from"] == fullset.START


def test_every_set_store_is_declared():
    files = {e["file"] for e in stores.STORES}
    for sym in fullset.SYMBOLS:
        assert {fullset.zero_store(sym), fullset.near_store(sym), fullset.mid_store(sym)} <= files


def test_core_spells_the_same_underlyings():
    from cherrypick.core import sources

    assert sources.FULL_SET == fullset.SYMBOLS
    names = {s.name for s in sources.SOURCES}
    for sym in fullset.SYMBOLS:
        assert {f"vendor-0dte-{sym.lower()}-60s-full", f"vendor-near-{sym.lower()}",
                f"vendor-mid-{sym.lower()}"} <= names  # fmt: skip


def test_a_request_file_may_name_only_a_declared_intraday_store(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"store": "SPX-near-1m.db", "requests": []}), encoding="utf-8")
    assert intradayfetch.request_store(ok) == "SPX-near-1m.db"
    plain = tmp_path / "plain.json"
    plain.write_text(json.dumps({"requests": []}), encoding="utf-8")
    assert intradayfetch.request_store(plain) == intradayfetch.DB_NAME
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"store": "../elsewhere.db", "requests": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        intradayfetch.request_store(bad)


def test_tally_counts_finished_and_refused_of_the_plan():
    from cherrypick.backtest import fullsetprogress as mod

    planned = [("A",), ("B",), ("C",), ("D",)]
    ledger = [("A", "complete"), ("B", "empty"), ("C", "refused"), ("Z", "complete")]
    assert mod.tally(planned, ledger) == {"done": 2, "total": 4, "refused": 1, "share": 0.5}
    up = mod.roll_up({"x": mod.part(1, 2), "y": mod.part(3, 8, 1)})
    assert up == {"done": 4, "total": 10, "refused": 1, "share": 0.4}


def test_estimate_counts_bars_strikes_and_sides():
    mod = _script()
    doc = {"requests": [{"interval": "5m", "start": "09:30", "end": "10:00", "strike_range": 2}]}
    assert mod.estimate(doc) == 7 * 2 * 5


def test_progress_reads_the_plan_against_each_ledger(tmp_path):
    """Before a plan, nothing is planned; after one, a finished request in a store counts."""
    import sqlite3

    from cherrypick.backtest import fullsetprogress as fp

    vendor, where = tmp_path / "vendor", tmp_path / "plan"
    vendor.mkdir()
    where.mkdir()
    assert fp.progress(vendor, where)["planned"] is False
    days = {"2026-11-13": ["SPXW"], "2026-11-16": ["SPXW"]}
    (where / "oi_plan.json").write_text(json.dumps({"sessions": days}), encoding="utf-8")
    conn = sqlite3.connect(vendor / fullset.zero_store("SPX"))
    conn.execute("CREATE TABLE vendor_sessions (trade_date TEXT, status TEXT)")
    conn.execute("INSERT INTO vendor_sessions VALUES ('2026-11-13', 'complete')")
    conn.commit()
    conn.close()
    out = fp.progress(vendor, where)
    assert out["planned"] is True and (out["from"], out["through"]) == ("2026-11-13", "2026-11-16")
    assert out["by_symbol"]["SPX"]["zero"] == {"done": 1, "total": 2, "refused": 0, "share": 0.5}
    assert out["by_symbol"]["QQQ"]["zero"]["done"] == 0
    assert out["by_part"]["zero"]["total"] == 2 * len(fullset.SYMBOLS)
    # A day the store records as listing no same-day expiry leaves the same-day total.
    conn = sqlite3.connect(vendor / fullset.zero_store("SPX"))
    conn.execute("CREATE TABLE vendor_unlisted_days (trade_date TEXT)")
    conn.execute("INSERT INTO vendor_unlisted_days VALUES ('2026-11-16')")
    conn.commit()
    conn.close()
    out = fp.progress(vendor, where)
    assert out["by_symbol"]["SPX"]["zero"] == {"done": 1, "total": 1, "refused": 0, "share": 1.0}
    assert out["by_symbol"]["QQQ"]["zero"]["total"] == 2


def test_spx_middle_expiries_take_every_trading_day_to_28_days_and_the_others_do_not():
    day = date(2026, 10, 26)  # a Monday
    daily = fullset.mid_daily_days("SPX")
    assert daily == 28 and fullset.mid_daily_days("QQQ") == 0
    spx = fullset.mid_expiries(day, daily)
    lo, hi = day + timedelta(days=fullset.MID_DAYS[0]), day + timedelta(days=daily)
    every = [d for d in fullset.sessions(lo.isoformat(), hi.isoformat())]
    assert set(every) <= set(spx) and date(2026, 11, 9) in spx  # a Monday 14 days out
    assert set(fullset.mid_expiries(day)) <= set(spx)  # the weeklies and monthlies stay
    assert date(2026, 11, 9) not in fullset.mid_expiries(day)
    plan = fullset.mid_requests("SPX", "2026-10-26", "2026-10-26")["requests"]
    assert {r["expiration"] for r in plan} == {e.isoformat() for e in spx}
    qqq = fullset.mid_requests("QQQ", "2026-10-26", "2026-10-26")["requests"]
    assert {r["expiration"] for r in qqq} == {e.isoformat() for e in fullset.mid_expiries(day)}


# --- the long part: monthlies 15-120 days out, every strike, at five minutes -------------------------


def test_long_expiries_are_the_monthlies_15_to_120_days_out():
    day = date(2026, 1, 30)  # February's monthly is 21 days out: inside the floor
    exps = fullset.long_expiries(day)
    lo, hi = fullset.LONG_DAYS
    assert exps == fullset.monthlies(day + timedelta(days=lo), day + timedelta(days=hi))
    assert exps == [date(2026, 2, 20), date(2026, 3, 20), date(2026, 4, 17), date(2026, 5, 15)]


def test_long_expiries_hold_a_monthly_exactly_15_and_120_days_out_and_not_one_day_more():
    feb, may = date(2026, 2, 20), date(2026, 5, 15)  # third Fridays
    assert feb in fullset.long_expiries(feb - timedelta(days=15))
    assert feb not in fullset.long_expiries(feb - timedelta(days=14))
    assert may in fullset.long_expiries(may - timedelta(days=120))
    assert may not in fullset.long_expiries(may - timedelta(days=121))


def test_long_part_is_spx_and_xsp_under_their_monthly_roots():
    assert fullset.LONG_SYMBOLS == ("SPX", "XSP")
    assert fullset.long_store("XSP") == "XSP-long-5m.db"
    assert fullset.SPEC["XSP"]["long_root"] == "XSP"
    assert fullset.long_store("SPX") == "SPX-long-5m.db"
    assert fullset.SPEC["SPX"]["long_root"] == "SPX" != fullset.SPEC["SPX"]["root"]


def test_long_requests_ask_for_every_strike_open_to_close_at_five_minutes():
    doc = fullset.long_requests("SPX", "2026-01-05", "2026-01-06")
    assert doc["store"] == "SPX-long-5m.db"
    assert len(doc["requests"]) == 2 * 3
    r = doc["requests"][0]
    assert (r["symbol"], r["session"], r["start"], r["end"], r["interval"]) == (
        "SPX", "2026-01-05", "09:30", "16:00", "5m")  # fmt: skip
    # Every strike: the 3-delta put sits far below the middle part's strike range.
    assert all("strike_range" not in r for r in doc["requests"])


def test_long_requests_are_refused_for_an_underlying_without_the_part():
    with pytest.raises(ValueError):
        fullset.long_requests("QQQ", "2026-01-05", "2026-01-05")


def test_plan_writes_the_long_file_for_each_long_underlying_only():
    files = fullset.plan("2026-01-05", "2026-01-05")
    assert {n for n in files if n.startswith("long_")} == {"long_SPX.json", "long_XSP.json"}
    for name in ("long_SPX.json", "long_XSP.json"):
        assert files[name]["store"] in fullset.INTRADAY_STORES
        assert files[name]["store"] in intradayfetch.STORES
    assert {r["symbol"] for r in files["long_XSP.json"]["requests"]} == {"XSP"}


def test_chain_fetches_the_long_part_last_of_the_options():
    steps = [s["step"] for s in _chain()]
    assert [s for s in steps if s.startswith("long-")] == [f"long-{s.lower()}" for s in fullset.LONG_SYMBOLS]
    assert steps[-3:] == ["long-spx", "long-xsp", "stock-minutes"]


def test_a_probe_of_the_long_part_runs_just_before_it():
    """A whole-chain window on a far monthly is asked of no other part, so ten of them go first: a
    vendor that will not serve one stops the chain there, not after days of refusals."""
    chain = _chain()
    steps = [s["step"] for s in chain]
    assert steps.index("probe-long") == steps.index("long-spx") - 1
    probe = chain[steps.index("probe-long")]["task_args"]["requests"]
    assert Path(probe).name == "sample_long.json"
    files = fullset.plan("2026-01-05", "2026-01-30")
    assert files["sample_long.json"] == fullset.sample(files["long_SPX.json"], fullset.SAMPLE_REQUESTS)


def test_the_long_store_is_declared_and_refreshed():
    entry = next(e for e in stores.STORES if e["file"] == "SPX-long-5m.db")
    assert entry["refreshed"] is True and "SPX-long-5m.db" in stores.REFRESHED
    # Its ledger spells the monthly root, not the middle store's SPXW.
    assert stores.OWN["SPX-long-5m.db"] == ("SPX",)
    entry = next(e for e in stores.STORES if e["file"] == "XSP-long-5m.db")
    assert entry["refreshed"] is True and "XSP-long-5m.db" in stores.REFRESHED
    assert stores.OWN["XSP-long-5m.db"] == ("XSP",)


def test_estimate_counts_a_whole_chain_at_the_declared_width():
    mod = _script()
    doc = {"requests": [{"interval": "5m", "start": "09:30", "end": "10:00"}]}
    assert mod.estimate(doc) == 7 * 2 * fullset.LONG_CHAIN_STRIKES


def test_progress_counts_the_long_part_for_spx_and_nothing_for_the_others(tmp_path):
    import sqlite3

    from cherrypick.backtest import fullsetprogress as fp

    vendor, where = tmp_path / "vendor", tmp_path / "plan"
    vendor.mkdir()
    where.mkdir()
    (where / "oi_plan.json").write_text(json.dumps({"sessions": {"2026-01-05": ["SPXW"]}}), encoding="utf-8")
    doc = fullset.long_requests("SPX", "2026-01-05", "2026-01-05")
    (where / "long_SPX.json").write_text(json.dumps(doc), encoding="utf-8")
    conn = sqlite3.connect(vendor / fullset.long_store("SPX"))
    conn.execute('CREATE TABLE intraday_chain_requests (symbol TEXT, session TEXT, expiration TEXT, '
                 'start TEXT, "end" TEXT, interval TEXT, status TEXT)')  # fmt: skip
    r = doc["requests"][0]
    key = (r["symbol"], r["session"], r["expiration"], r["start"], r["end"], r["interval"])
    conn.execute("INSERT INTO intraday_chain_requests VALUES (?, ?, ?, ?, ?, ?, 'complete')", key)
    conn.commit()
    conn.close()
    out = fp.progress(vendor, where)
    assert "long" in fp.PARTS
    assert out["by_symbol"]["SPX"]["long"] == {"done": 1, "total": 3, "refused": 0, "share": 0.3333}
    assert out["by_symbol"]["XSP"]["long"] == {"done": 0, "total": 0, "refused": 0, "share": None}
    assert out["by_part"]["long"]["total"] == 3

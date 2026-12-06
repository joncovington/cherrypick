"""The automation backtest script (packages/backtest/scripts/automation_backtest.py): which store a run reads,
that the vendor's is refused once its licence ends, and where a result goes. The replay itself is
`cherrypick.automations.driver`, held to the paper loop by the automations package's own tests."""

from __future__ import annotations

import copy
import importlib.util
import inspect
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cherrypick.core import sources as src

from cherrypick.backtest import paths

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_spec = importlib.util.spec_from_file_location("automation_backtest", SCRIPTS / "automation_backtest.py")
ab = importlib.util.module_from_spec(_spec)
sys.modules["automation_backtest"] = ab
_spec.loader.exec_module(ab)

SPAN = {"first": "2022-05-16", "last": "2026-11-13", "sessions": 1131}
INV = {
    "sources": {
        "recorded-0dte": {"symbols": {"SPX": {"first": "2026-10-13", "last": "2026-11-13", "sessions": 24}}},
        "vendor-0dte-spx-60s": {"store": SPAN},
    }
}


def test_the_finest_covering_store_is_chosen_and_the_vendors_only_while_licensed():
    recent = ab.choose_source("SPX", "2026-10-13", "2026-11-13", None, licensed_ok=True, inv=INV)
    assert recent.name == "recorded-0dte", "our recording, the finer cadence, covers it"
    older = ab.choose_source("SPX", "2023-01-03", "2023-12-29", None, licensed_ok=True, inv=INV)
    assert older.name == "vendor-0dte-spx-60s"
    with pytest.raises(ab.Refused, match="no store covers SPX 0DTE chains 2023-01-03..2023-12-29"):
        ab.choose_source("SPX", "2023-01-03", "2023-12-29", None, licensed_ok=False, inv=INV)
    with pytest.raises(ab.Refused, match="licence does not allow new work"):
        ab.choose_source("SPX", "2023-01-03", "2023-12-29", "vendor-0dte-spx-60s", licensed_ok=False, inv=INV)
    with pytest.raises(ab.Refused, match="not a same-day chain store"):
        ab.choose_source("SPX", "2023-01-03", "2023-12-29", "dolt-chains", licensed_ok=True, inv=INV)


def test_a_store_path_follows_its_source_and_a_result_follows_its_licence(managed_home):
    from cherrypick.backtest import settings

    s = settings.resolve({"enabled": True})
    assert ab.store_path(src.by_name("recorded-0dte"), s).as_posix().endswith("data/gex/gex_history.db")
    assert ab.store_path(src.by_name("vendor-0dte-spx-60s"), s) == paths.vendor_dir(s) / "SPX-60s.db"
    assert paths.automations_dir(True) == paths.results_dir() / "automations"
    assert paths.automations_dir(False) == paths.data_dir() / "automations"


EOD_INV = {
    "sources": {
        "dolt-chains": {
            "symbols": {
                "SPY": {
                    "first": "2019-02-09",
                    "last": "2026-11-13",
                    "sessions": 1313,
                    "years": {"2023": 151, "2024": 182, "2025": 258},
                }
            }
        },
        "vendor-eod-chains": {"store": {"first": "2016-01-04", "last": "2026-11-13", "sessions": None}},
    }
}


def test_a_multi_day_arm_reads_end_of_day_chains_chosen_by_coverage():
    assert ab.same_day({"a": {"expiry": {"kind": "dte", "days": 0}}})
    assert not ab.same_day({"a": {"expiry": {"kind": "calendar", "days": 20}}})
    daily = ab.choose_eod_source(
        "SPY", "2025-01-02", "2025-12-31", None, licensed_ok=False, inv=EOD_INV, min_density=0.95
    )
    assert daily.name == "dolt-chains"
    with pytest.raises(ab.Refused, match="no end-of-day chains cover SPY 2023-01-03..2023-12-29"):
        ab.choose_eod_source(
            "SPY", "2023-01-03", "2023-12-29", None, licensed_ok=False, inv=EOD_INV, min_density=0.95
        )
    thin = ab.choose_eod_source(
        "SPY", "2023-01-03", "2023-12-29", None, licensed_ok=False, inv=EOD_INV, min_density=0.5
    )
    assert thin.name == "dolt-chains", "a weekly entry may accept the thinner years knowingly"
    with pytest.raises(ab.Refused, match="not an end-of-day chain source"):
        ab.choose_eod_source(
            "SPY",
            "2025-01-02",
            "2025-12-31",
            "recorded-0dte",
            licensed_ok=True,
            inv=EOD_INV,
            min_density=0.95,
        )
    with pytest.raises(ab.Refused, match="licence does not allow new work"):
        ab.choose_eod_source(
            "SPY",
            "2025-01-02",
            "2025-12-31",
            "vendor-eod-chains",
            licensed_ok=False,
            inv=EOD_INV,
            min_density=0.95,
        )


def test_the_vendor_eod_loader_spells_rights_ours_and_computes_delta_from_mids(tmp_path):
    import sqlite3

    from cherrypick.core import bs

    db = tmp_path / "eod_chains.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT, session TEXT, expiration TEXT, strike REAL, right TEXT, "
        "bid REAL, ask REAL, close REAL, volume REAL, bid_size REAL, ask_size REAL)"
    )
    years = 20 / 365
    for k in (290.0, 300.0, 310.0):
        for right in ("CALL", "PUT"):
            px = bs.price(300.0, k, years, 0.2, right[0], 0.0)
            conn.execute(
                "INSERT INTO eod_chain_quotes VALUES "
                "('GLD', '2026-03-02', '2026-03-22', ?, ?, ?, ?, 0, 0, 0, 0)",
                (k, right, round(px - 0.05, 2), round(px + 0.05, 2)),
            )
    conn.commit()
    conn.close()
    got = ab.vendor_eod_loader(db, "GLD")("2026-03-02")
    rows = got["2026-03-22"]
    assert {r["right"] for r in rows} == {"C", "P"}
    atm_call = next(r for r in rows if r["strike"] == 300.0 and r["right"] == "C")
    assert atm_call["delta"] is not None and 0.45 < atm_call["delta"] < 0.6


def test_declared_volume_is_read_from_the_recorded_bars_and_refused_where_they_do_not_reach(tmp_path):
    import sqlite3

    db = tmp_path / "profile_bars.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE profile_bars (symbol TEXT, ts_ms INTEGER, contract TEXT, et_day TEXT, et_time TEXT, "
        "open REAL, high REAL, low REAL, close REAL, volume REAL, fetched_at REAL)"
    )
    for hhmm, vol in (("09:29", 5.0), ("09:30", 100.0), ("09:31", 120.0), ("16:00", 9.0)):
        conn.execute(
            "INSERT INTO profile_bars VALUES ('SPY', 0, 'SPY', '2026-11-13', ?, 1, 1, 1, 1, ?, 0)",
            (hhmm, vol),
        )
    conn.commit()
    conn.close()
    assert ab.profile_volumes("SPY", db) == {"2026-11-13": {570: 100.0, 571: 120.0}}
    inv = {"sources": {"profile-bars": {"symbols": {"SPY": {
        "first": "2026-11-05", "last": "2026-11-13", "sessions": 7, "years": {"2026": 7}
    }}}}}  # fmt: skip
    ab.check_volume({"SPY"}, "2026-11-05", "2026-11-13", inv=inv, min_density=0.95)
    with pytest.raises(ab.Refused, match="no one-minute volume covers SPY 2026-10-01..2026-11-13"):
        ab.check_volume({"SPY"}, "2026-10-01", "2026-11-13", inv=inv, min_density=0.95)
    with pytest.raises(ab.Refused, match="no one-minute volume covers QQQ"):
        ab.check_volume({"QQQ"}, "2026-11-05", "2026-11-13", inv=inv, min_density=0.95)


def _arm(expiry, entry):
    import copy

    from cherrypick.automations import arms

    a = copy.deepcopy(arms.load_arms()["gld-call-spread-20d"])
    a.update(expiry=expiry, entry=entry)
    return a


def test_an_entry_inside_the_session_on_a_later_expiry_reads_the_full_sets_intraday_stores():
    later = {"kind": "calendar", "days": 20}
    assert ab.intraday({"a": _arm(later, {"kind": "time", "at": "12:30", "window": 5})})
    assert not ab.intraday({"a": _arm(later, {"kind": "time", "at": "15:55", "window": 5})}), (
        "at the close: EOD"
    )
    assert not ab.intraday(
        {"a": _arm({"kind": "dte", "days": 0}, {"kind": "time", "at": "12:30", "window": 5})}
    )
    span = {
        "first": "2020-01-02",
        "last": "2026-11-13",
        "sessions": src.trading_days("2020-01-02", "2026-11-13"),
    }
    inv = {"sources": {"vendor-mid-gld": {"store": span}, "vendor-eod-chains": {"symbols": {"GLD": span}}}}
    got = ab.choose_intraday_source(
        "GLD", "2024-01-02", "2024-12-31", None, licensed_ok=True, inv=inv, min_density=0.95
    )
    assert got.name == "vendor-mid-gld"
    with pytest.raises(ab.Refused, match="no intraday chain store covers GLD"):
        ab.choose_intraday_source(
            "GLD", "2024-01-02", "2024-12-31", None, licensed_ok=False, inv=inv, min_density=0.95
        )
    with pytest.raises(ab.Refused, match="not one of the full set's intraday chain stores"):
        ab.choose_intraday_source("GLD", "2024-01-02", "2024-12-31", "vendor-eod-chains", licensed_ok=True,
                                  inv=inv,
                                  min_density=0.95)  # fmt: skip
    with pytest.raises(ab.Refused, match="licence does not allow new work"):
        ab.choose_intraday_source("GLD", "2024-01-02", "2024-12-31", "vendor-near-gld", licensed_ok=False,
                                  inv=inv,
                                  min_density=0.95)  # fmt: skip


def test_the_load_reports_each_step_and_closes_before_the_sessions_phase(tmp_path, monkeypatch):
    import json

    from cherrypick.core import progress

    path = tmp_path / "q1.json"
    monkeypatch.setenv(progress.ENV, str(path))
    rep = progress.Reporter("automation_backtest-run")  # the default throttle: the file is what is read
    seen = []

    def at(name):
        def stub(*_a, **_kw):
            phases = json.loads(path.read_text(encoding="utf-8"))["phases"]
            load = next((p for p in phases if p["name"] == "load"), None)
            if load is not None:
                seen.append((name, load["current"], load["done"], load["total"]))
            return {"active": True} if name == "licensing" else {}

        return stub

    monkeypatch.setattr(ab.licensing, "status", at("licensing"))
    monkeypatch.setattr(ab.src_inventory, "load", lambda: {})
    monkeypatch.setattr(ab, "choose_source", lambda *_a, **_kw: src.by_name("recorded-0dte"))
    monkeypatch.setattr(ab, "check_volume", at("volume"))
    monkeypatch.setattr(ab.volindex, "closes", lambda _s: {})
    monkeypatch.setattr(ab, "store_path", lambda *_a: tmp_path / "store.db")
    monkeypatch.setattr(ab, "index_daily", lambda _s: [])
    monkeypatch.setattr(ab.history, "StoreHistory", at("history"))
    arms = {"a": _arm({"kind": "dte", "days": 0}, {"kind": "time", "at": "10:00", "window": 5})}
    ab.prepare(arms, "SPX", "2026-11-02", "2026-11-13", None, {}, min_density=0.95, rep=rep)
    assert seen == [
        ("licensing", "source", 0, 3),
        ("volume", "volumes", 1, 3),
        ("history", "history", 2, 3),
    ], "each step is named while it runs, the ones before it counted done"
    assert [p["name"] for p in rep.doc["phases"]] == [], "closed: the sessions phase is not nested under it"
    seen.clear()
    got = ab.prepare(arms, "SPX", "2026-11-02", "2026-11-13", None, {}, min_density=0.95)
    assert got[0].name == "recorded-0dte" and seen == [] and rep.doc["phases"] == [], "no reporter, no load"


def test_the_intraday_history_reads_the_symbols_three_stores(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path)
    h = ab.intraday_history("spx", {}, [])
    assert [p.name for p, _ in h.stores] == ["SPX-near-1m.db", "SPX-mid-5m.db"]
    assert [step for _, step in h.stores] == [1, 5] and h.root == "SPXW" and h.zero is None


def _phases(rep):
    return [
        (p["name"], p["done"], p["total"], p.get("current")) for p in rep.doc["phases"] if p["name"] != "load"
    ]


def test_the_volumes_step_counts_each_symbol_it_reads_in_a_phase_of_its_own(tmp_path, monkeypatch):
    from cherrypick.core import progress

    monkeypatch.setenv(progress.ENV, str(tmp_path / "q1.json"))
    rep = progress.Reporter("automation_backtest-run")
    seen = []

    def volumes(symbol):
        seen.append((symbol, _phases(rep)))
        return {}

    monkeypatch.setattr(ab.licensing, "status", lambda *_a, **_kw: {"active": True})
    monkeypatch.setattr(ab.src_inventory, "load", lambda: {})
    monkeypatch.setattr(ab, "choose_source", lambda *_a, **_kw: src.by_name("recorded-0dte"))
    monkeypatch.setattr(ab, "check_volume", lambda *_a, **_kw: None)
    monkeypatch.setattr(ab, "volume_symbols", lambda _arms: {"QQQ", "SPY"})
    monkeypatch.setattr(ab, "profile_volumes", volumes)
    monkeypatch.setattr(ab.volindex, "closes", lambda _s: {})
    monkeypatch.setattr(ab, "store_path", lambda *_a: tmp_path / "store.db")
    monkeypatch.setattr(ab, "index_daily", lambda _s: [])
    monkeypatch.setattr(ab.history, "StoreHistory", lambda *_a, **_kw: None)
    arms = {"a": _arm({"kind": "dte", "days": 0}, {"kind": "time", "at": "10:00", "window": 5})}
    ab.prepare(arms, "SPX", "2026-11-02", "2026-11-13", None, {}, min_density=0.95, rep=rep)
    assert seen == [
        ("QQQ", [("volume-symbols", 0, 2, None)]),
        ("SPY", [("volume-symbols", 1, 2, None)]),
    ], "each symbol is counted done once its bars are read"
    assert _phases(rep) == [], "closed with the step: nothing is left nested under the load"


def test_the_intraday_history_counts_each_store_it_reads(tmp_path, monkeypatch):
    import sqlite3

    from cherrypick.core import progress

    from cherrypick.backtest import intradayfetch

    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path)
    for name in ("SPX-near-1m.db", "SPX-mid-5m.db"):
        conn = sqlite3.connect(tmp_path / name)
        conn.executescript(intradayfetch.SCHEMA)
        conn.close()
    monkeypatch.setenv(progress.ENV, str(tmp_path / "q2.json"))
    rep = progress.Reporter("automation_backtest-run")
    seen, by = [], []
    real = ab.history.IntradayChainHistory._sessions

    def read(path, root):
        seen.append(_phases(rep))
        by.extend(p.get("by") for p in rep.doc["phases"] if p["name"] == "stores")
        return real(path, root)

    monkeypatch.setattr(ab.history.IntradayChainHistory, "_sessions", staticmethod(read))
    step = ab._LoadSteps(rep)
    step("history")
    ab.intraday_history("spx", {}, [], step)
    assert seen == [[("stores", 0, 2, None)], [("stores", 1, 2, None)]]
    assert _phases(rep) == [], "the stores phase closes when the history is built"
    assert by == [None, None], "stores are not a symbol's own progress, so no per-symbol split"


def test_the_summary_sets_floor_settled_trades_beside_the_whole_net():
    def trade(net, **more):
        return {"arm": "a", "net": {"verdict": net}, **more}

    book = SimpleNamespace(
        why={"a": {"entered": 3}}, trades=[trade(100.0), trade(50.0), trade(-400.0, floor_settled=True)]
    )
    got = ab.summarise(book)["a"]
    assert (got["trades"], got["net"]) == (3, -250.0)
    assert (got["floor_settled"], got["net_priced"], got["mean_net_priced"]) == (1, 150.0, 75.0)
    book.trades = book.trades[:2]
    assert "floor_settled" not in ab.summarise(book)["a"]
    book.trades = [trade(-400.0, floor_settled=True)]
    only = ab.summarise(book)["a"]
    assert (only["net_priced"], only["mean_net_priced"]) == (None, None)
    book.trades = [trade(100.0, estimated=True), trade(50.0)]
    assert ab.summarise(book)["a"]["estimated"] == 1


def test_the_summary_sets_entries_against_the_sessions_open_and_the_fill_and_close_model():
    t = {"arm": "a", "exit_kind": "time", "net": {"verdict": -5.0, "mid": 1.0, "stress": -9.0}}
    book = SimpleNamespace(why={"a": {"entered": 1, "entry_not_due": 4, "no_far_expiry": 5}}, trades=[t])
    got = ab.summarise(book, {"a": {"exit": {"close_before_expiry_min": 60}}})["a"]
    assert (got["entered"], got["available"], got["entries"]["passed_over"]) == (1, 6, 4)
    assert got["entries"]["share"] == round(1 / 6, 4) and "no_far_expiry" in got["entries"]["warning"]
    assert got["net_by_kind"] == {"mid": 1.0, "verdict": -5.0, "stress": -9.0}
    assert got["closes"][0]["kind"] == "time" and got["closes"][0]["quoted"] == 1
    assert got["exit_rules"] == {"close_before_expiry_min": 60}


def test_one_contract_sets_the_size_and_the_groups_caps_aside_and_leaves_the_saved_arm():
    saved = {"name": "a", "size": {"allocation_pct": 5, "compound": True}, "budget": {"group_max_risk": 900}}
    one = ab.one_contract(saved)
    assert one["size"] == {"contracts": 1} and "budget" not in one
    assert saved["size"] == {"allocation_pct": 5, "compound": True} and "budget" in saved


@pytest.fixture
def stub_run(monkeypatch, tmp_path):
    """`cmd_run` over stubs: one saved automation, a history of four sessions, no store read. Records
    the arms the replay and the pre-flight were handed."""
    arm = {"name": "a", "symbol": "SPY", "weekdays": [0, 1, 2, 3, 4], "size": {"allocation_pct": 5},
           "budget": {"group_max_risk": 500}, "expiry": {"kind": "dte", "days": 0}, "legs": []}  # fmt: skip
    seen: dict = {"replayed": [], "checked": []}
    days = ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"]
    h = SimpleNamespace(sessions=days, close_only=False, daily=[])
    store = tmp_path / "store.db"
    monkeypatch.setattr(ab.settings, "load", lambda _p: {})
    monkeypatch.setattr(ab.ens_config, "load_config", lambda: {})
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: {"a": arm})
    monkeypatch.setattr(ab.ens_config, "signal_versions", lambda cfg, names: {})
    monkeypatch.setattr(ab, "prepare", lambda *a, **k: (src.by_name("recorded-0dte"), store, h, {}, {}))
    monkeypatch.setattr(ab.events, "load_calendar", lambda path=None: None)
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: tmp_path / "out")

    reader = inspect.signature(ab.preflight.read_session)

    def read(a, hist, session, **reads):
        reader.bind(a, hist, session, **reads)  # what the driver hands the pre-flight, the reader takes
        seen["checked"].append(a)
        refuse = seen.get("refuse", [])
        return {**{c: c not in refuse for c in ab.preflight.CHECKS}, "why": dict.fromkeys(refuse, "stub")}

    def run(arms, hist, sessions, **kw):
        seen["replayed"].append(arms)
        book = kw["book"]
        book.why.setdefault("a", ab.driver.Counter())["entered"] += 1
        for n in arms if seen.get("trade") else ():
            book.trades.append(
                {"arm": n, "session": sessions[0], "entry_minute": 600, "net": {"verdict": 1.0}}
            )
        return book

    monkeypatch.setattr(ab.preflight, "read_session", read)
    monkeypatch.setattr(ab.preflight, "sample", lambda sessions, weekdays: sessions[:1])
    monkeypatch.setattr(ab.driver, "run", run)
    return seen


def _args(*more):
    return ["run", "--arms", "a", "--symbol", "SPY", "--name", "builder-a-2612041000", "--from", "2026-03-02",
            "--to", "2026-03-05", *more]  # fmt: skip


def _result(tmp_path):
    return json.loads((tmp_path / "out" / "builder-a-2612041000.json").read_text(encoding="utf-8"))


def test_a_pre_flight_refusal_stops_the_run_before_any_session_and_says_why(stub_run, capsys, tmp_path):
    stub_run["refuse"] = ["expiry"]
    assert ab.main(_args()) == 2
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["ok"] is False and last["error"].startswith("pre-flight:") and "a: expiry" in last["error"]
    assert stub_run["replayed"] == [] and not (tmp_path / "out").exists()


def test_go_on_replays_past_a_refusal_and_the_result_says_so(stub_run, capsys, tmp_path):
    stub_run["refuse"] = ["expiry"]
    assert ab.main(_args("--go-on")) == 0
    assert len(stub_run["replayed"]) == 4
    doc = _result(tmp_path)
    assert doc["preflight"]["went_on"] is True and doc["preflight"]["refused"] == ["a: expiry"]
    assert doc["sizing"] == "as_saved" and "saved_size" not in doc


def test_one_contract_replays_at_one_contract_and_keeps_the_saved_automation(stub_run, tmp_path):
    assert ab.main(_args("--one-contract")) == 0
    assert all(
        arms["a"]["size"] == {"contracts": 1} and "budget" not in arms["a"] for arms in stub_run["replayed"]
    )
    assert stub_run["checked"][0]["size"] == {"contracts": 1}
    doc = _result(tmp_path)
    assert doc["sizing"] == "one_contract"
    assert doc["arms"]["a"]["size"] == {"allocation_pct": 5}, "the result keeps the automation as saved"
    assert doc["preflight"]["went_on"] is False


ORB = {"kind": "orb", "minutes": 60, "direction": "above", "latest": "12:00", "single_shot": True}


def test_a_run_queues_its_placebo_only_when_asked_and_an_arm_enters_on_a_signal(
    stub_run, monkeypatch, capsys
):
    stub_run["trade"] = True
    added = []
    monkeypatch.setattr(ab, "queue_add", lambda *a, **k: added.append((a, k)) or {"id": 7})
    assert ab.main(_args("--queue-placebo")) == 0
    assert added == [] and json.loads(capsys.readouterr().out.strip().splitlines()[-1])["placebo"] is None
    arm = {**ab.ens_config.load_arms({})["a"], "entry": ORB}
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: {"a": arm})
    assert ab.main(_args()) == 0 and added == []
    assert ab.main(_args("--queue-placebo")) == 0
    (study, kind, spec), kw = added[0]
    assert (study, kind, kw["step"]) == ("builder", "script", "a-2612041000-placebo")
    assert spec == {"path": ab.DRIVER, "args": ["placebo", "--name", "builder-a-2612041000"]}
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["placebo"] == {
        "queued": True,
        "task": 7,
    }


@pytest.fixture
def placebo_run(monkeypatch, tmp_path):
    """A written result of one signal-entered arm over 40 sessions, and a replay that fills each
    placebo arm at a net of its own."""
    days = [f"2026-03-{d:02d}" for d in range(1, 29)] + [f"2026-04-{d:02d}" for d in range(1, 13)]
    arm = {"name": "a", "symbol": "SPY", "entry": ORB, "size": {"contracts": 1}, "legs": []}
    trades = [{"arm": "a", "session": d, "entry_minute": 600 + i % 30, "net": {"verdict": 80.0 + i % 9}}
              for i, d in enumerate(days)]  # fmt: skip
    out = tmp_path / "out"
    out.mkdir()
    doc = {"name": "builder-a-2612041000", "symbol": "SPY", "source": "recorded-0dte", "arms": {"a": arm},
           "sizing": "as_saved", "sessions": [days[0], days[-1]], "session_count": 40,
           "trades": trades}  # fmt: skip
    (out / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    h = SimpleNamespace(sessions=days, close_only=False, daily=[])
    monkeypatch.setattr(ab.settings, "load", lambda _p: {})
    monkeypatch.setattr(ab.ens_config, "load_config", lambda: {})
    monkeypatch.setattr(ab, "prepare", lambda *a, **k: (src.by_name("recorded-0dte"), tmp_path, h, {}, {}))
    monkeypatch.setattr(ab.events, "load_calendar", lambda path=None: None)
    monkeypatch.setattr(paths, "automations_dir", lambda licensed: out)
    seen = []

    def run(arms, hist, sessions, **kw):
        seen.append(arms)
        book = kw["book"]
        for n, a in arms.items():
            assert a["entry"]["kind"] == "time" and a["legs"] == arm["legs"]
            book.trades.append(
                {"arm": n, "session": sessions[0], "net": {"verdict": float(int(n.split("~p")[1][:2]) % 5)}}
            )
        return book

    monkeypatch.setattr(ab.driver, "run", run)
    return {"out": out, "seen": seen, "doc": doc}


def test_the_placebo_replays_every_session_and_writes_its_answer_once(placebo_run, capsys):
    from cherrypick.backtest import placebo

    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 0
    written = json.loads(
        (placebo_run["out"] / "builder-a-2612041000.placebo.json").read_text(encoding="utf-8")
    )
    assert written["kind"] == placebo.KIND and written["rule"] == placebo.RULE
    assert len(placebo_run["seen"]) == 40 and all(
        len(a) == placebo.RULE["draws"] for a in placebo_run["seen"]
    )
    a = written["arms"]["a"]
    assert a["answer"] == placebo.YES and a["placebo_trades"] == 40 * placebo.RULE["draws"]
    capsys.readouterr()
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 1
    assert "write-once" in json.loads(capsys.readouterr().out)["error"]


def test_a_run_with_no_signal_entry_writes_no_placebo(placebo_run, capsys):
    doc = {
        **placebo_run["doc"],
        "arms": {"a": {**placebo_run["doc"]["arms"]["a"], "entry": {"kind": "time", "at": "10:00"}}},
    }
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 0
    assert json.loads(capsys.readouterr().out)["path"] is None
    assert not (placebo_run["out"] / "builder-a-2612041000.placebo.json").exists()


def test_a_placebo_held_overnight_is_handed_to_the_next_session_to_manage(placebo_run, monkeypatch):
    first = "2026-03-01"
    seen = []

    def run(arms, hist, sessions, **kw):
        book = kw["book"]
        for p in book.open:  # the driver manages a position only through its arm: a missing one raises
            assert p.arm in arms
        seen.append(arms)
        if sessions[0] == first:
            book.open.append(SimpleNamespace(arm=sorted(arms)[0]))
        return book

    monkeypatch.setattr(ab.driver, "run", run)
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 0
    kept = sorted(seen[0])[0]
    assert all(kept in a for a in seen[1:]) and len(seen) == 40


def test_the_placebo_refuses_a_store_that_moved_since_the_run(placebo_run, capsys):
    doc = {**placebo_run["doc"], "session_count": 39}
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 2
    assert "differ from the run's" in json.loads(capsys.readouterr().out)["error"]
    assert not (placebo_run["out"] / "builder-a-2612041000.placebo.json").exists()


def test_a_run_of_signal_and_fixed_time_arms_queues_one_placebo(stub_run, monkeypatch):
    stub_run["trade"] = True
    base = ab.ens_config.load_arms({})["a"]
    arms = {"a": {**base, "entry": ORB}, "b": {**base, "name": "b", "entry": {"kind": "time", "at": "10:00"}}}
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: arms)
    added = []
    monkeypatch.setattr(ab, "queue_add", lambda *a, **k: added.append(a) or {"id": 3})
    assert ab.main(["run", "--arms", "b,a", "--symbol", "SPY", "--name", "builder-a-2612041000",
                    "--from", "2026-03-02", "--to", "2026-03-05", "--queue-placebo"]) == 0  # fmt: skip
    assert len(added) == 1


def test_a_queue_that_fails_costs_the_placebo_never_the_written_run(stub_run, monkeypatch, capsys, tmp_path):
    stub_run["trade"] = True
    arm = {**ab.ens_config.load_arms({})["a"], "entry": ORB}
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: {"a": arm})

    def broken(*_a, **_k):
        raise OSError("the queue is locked")

    monkeypatch.setattr(ab, "queue_add", broken)
    assert ab.main(_args("--queue-placebo")) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["placebo"] == {"queued": False, "why": "the queue is locked"}
    assert any("placebo was not queued" in w for w in out["warnings"])
    assert _result(tmp_path)["name"] == "builder-a-2612041000"


def test_a_one_contract_run_has_its_placebo_replayed_at_one_contract(placebo_run):
    doc = {**placebo_run["doc"], "sizing": "one_contract"}
    doc["arms"] = {"a": {**doc["arms"]["a"], "size": {"max_risk": 900}, "budget": {"group_max_risk": 1}}}
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 0
    assert all(
        p["size"] == {"contracts": 1} and "budget" not in p
        for arms in placebo_run["seen"]
        for p in arms.values()
    )


def test_a_missing_run_or_a_moved_store_is_refused(placebo_run, capsys, monkeypatch, tmp_path):
    assert ab.main(["placebo", "--name", "builder-a-2612041001"]) == 1
    doc = {**placebo_run["doc"], "store": "vendor/elsewhere.db"}
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    capsys.readouterr()
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 2
    assert "differ from the run's" in json.loads(capsys.readouterr().out)["error"]


def test_a_signal_arm_that_never_traded_queues_no_placebo(stub_run, monkeypatch):
    arm = {**ab.ens_config.load_arms({})["a"], "entry": ORB}
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: {"a": arm})
    added = []
    monkeypatch.setattr(ab, "queue_add", lambda *a, **k: added.append(a) or {"id": 3})
    assert ab.main(_args("--queue-placebo")) == 0 and added == []


# --- the filtered control (#1792) ----------------------------------------------------------------------
ABOVE = {
    "kind": "range",
    "a": {"name": "close"},
    "low": 1,
    "high": 100000,
    "direction": "enters",
    "seed": True,
}
FILTERED_ENTRY = {
    "kind": "trigger",
    "trigger": {
        "signal": {"kind": "gap", "direction": "up", "pct": 0.1, "only_when": [ABOVE]},
        "window": {"open": "09:45", "close": "12:00"},
        "within": 5,
    },
    "bar_minutes": 5,
}


def test_a_signal_with_filters_queues_its_filtered_control_beside_the_plain_one(
    stub_run, monkeypatch, capsys
):
    stub_run["trade"] = True
    arm = {**ab.ens_config.load_arms({})["a"], "entry": FILTERED_ENTRY}
    monkeypatch.setattr(ab.ens_config, "load_arms", lambda cfg: {"a": arm})
    added = []
    monkeypatch.setattr(ab, "queue_add", lambda *a, **k: added.append((a, k)) or {"id": len(added)})
    assert ab.main(_args("--queue-placebo")) == 0
    assert [(a[2]["args"], k["step"]) for a, k in added] == [
        (["placebo", "--name", "builder-a-2612041000"], "a-2612041000-placebo"),
        (["placebo", "--name", "builder-a-2612041000", "--filtered"], "a-2612041000-placebo-filtered"),
    ]
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["placebo"] == {
        "queued": True,
        "task": 1,
        "filtered": {"queued": True, "task": 2},
    }


def test_the_filtered_control_replays_inside_the_filters_into_its_own_file(placebo_run, monkeypatch, capsys):
    from cherrypick.backtest import placebo

    doc = {**placebo_run["doc"], "arms": {"a": {**placebo_run["doc"]["arms"]["a"], "entry": FILTERED_ENTRY}}}
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    seen = []

    def run(arms, hist, sessions, **kw):
        seen.append(arms)
        for n, a in arms.items():
            assert a["entry"]["trigger"]["only_when"] == [ABOVE] and a["entry"]["bar_minutes"] == 5
            kw["book"].trades.append({"arm": n, "session": sessions[0], "net": {"verdict": 1.0}})
        return kw["book"]

    monkeypatch.setattr(ab.driver, "run", run)
    assert ab.main(["placebo", "--name", "builder-a-2612041000", "--filtered"]) == 0
    written = json.loads(
        (placebo_run["out"] / "builder-a-2612041000.filtered-placebo.json").read_text(encoding="utf-8")
    )
    assert written["kind"] == placebo.KIND_FILTERED
    assert written["arms"]["a"]["question"] == placebo.QUESTION_FILTERED
    assert all(n.startswith("a~f") for arms in seen for n in arms)
    assert not (placebo_run["out"] / "builder-a-2612041000.placebo.json").exists()  # the plain one's own
    # A run whose signal keeps no filters has no filtered control.
    (placebo_run["out"] / "builder-a-2612041000.filtered-placebo.json").unlink()
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(
        json.dumps(placebo_run["doc"]), encoding="utf-8"
    )
    capsys.readouterr()
    assert ab.main(["placebo", "--name", "builder-a-2612041000", "--filtered"]) == 0
    assert json.loads(capsys.readouterr().out)["path"] is None


def test_the_filtered_control_is_queued_only_for_an_arm_with_filters_that_traded(monkeypatch):
    plain = copy.deepcopy(FILTERED_ENTRY)
    del plain["trigger"]["signal"]["only_when"]
    added = []
    monkeypatch.setattr(ab, "queue_add", lambda *a, **k: added.append(k["step"]) or {"id": len(added)})
    out = ab.queue_placebo(
        "builder-x", {"a": {"entry": plain}, "b": {"entry": FILTERED_ENTRY}}, [{"arm": "a"}]
    )
    assert "filtered" not in out and added == ["x-placebo"]


def test_the_filtered_control_rides_the_plain_ones_draws_beside_an_arm_without_filters(
    placebo_run, monkeypatch
):
    """Shown to fail: the filtered step drawing for its own arms alone, so an arm after one without
    filters is handed another arm's minutes."""
    from cherrypick.backtest import placebo

    doc = placebo_run["doc"]
    b = {**doc["arms"]["a"], "name": "b", "entry": FILTERED_ENTRY}
    trades = doc["trades"] + [{**t, "arm": "b", "entry_minute": t["entry_minute"] + 60} for t in doc["trades"]]
    doc = {**doc, "arms": {"a": doc["arms"]["a"], "b": b}, "trades": trades}
    (placebo_run["out"] / "builder-a-2612041000.json").write_text(json.dumps(doc), encoding="utf-8")
    minutes: dict[str, dict] = {"~p": {}, "~f": {}}

    def run(arms, hist, sessions, **kw):
        for n, a in arms.items():
            if n.startswith("b~"):
                e = a["entry"]
                minutes[n[1:3]][(sessions[0], n[3:])] = e.get("at") or e["trigger"]["at"]
            kw["book"].trades.append({"arm": n, "session": sessions[0], "net": {"verdict": 1.0}})
        return kw["book"]

    monkeypatch.setattr(ab.driver, "run", run)
    assert ab.main(["placebo", "--name", "builder-a-2612041000"]) == 0
    assert ab.main(["placebo", "--name", "builder-a-2612041000", "--filtered"]) == 0
    assert minutes["~p"] and minutes["~f"] == minutes["~p"]
    written = json.loads(
        (placebo_run["out"] / "builder-a-2612041000.filtered-placebo.json").read_text(encoding="utf-8")
    )
    assert set(written["arms"]) == {"b"}, "only the arm with filters is answered"

"""Item 127's script (ivr_single_names_item127.py): invented chains and trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import bs, progress, robustness, studyresult
from cherrypick.core import calendar as cal
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "ivr_single_names_item127",
    Path(__file__).resolve().parents[1] / "scripts" / "ivr_single_names_item127.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

MARKET = ({}, {})  # no SPY or VIX closes: the long run's market words stay empty, nothing local is read


@pytest.fixture(autouse=True)
def _quick_drawdown(monkeypatch):
    """The B13 drawdown bootstrap counted, not run: the kit's own tail bar already runs one per arm."""
    monkeypatch.setattr(m.robustness, "drawdown_range", lambda nets, **kw: {"evidence_trades": len(nets)})


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_universe_leaves_out_item_92s_funds_and_the_thin_names():
    assert not {"SPY", "QQQ", "IWM", "GLD", "CL", "JNJ", "KMB"} & set(m.NAMES)
    assert len(m.NAMES) == len(set(m.NAMES)) == 28 and set(m.FUNDS) <= set(m.NAMES)
    assert m.ARMS == ("put-ivr30", "spread-ivr30")


# --------------------------------------------------------------------------- the calendar and the IV


def test_monthly_expiries_and_the_entry_day():
    assert m.is_monthly("2025-03-21") and not m.is_monthly("2025-03-14")
    assert m.is_monthly("2025-04-17"), "the Thursday before Good Friday"
    assert m.entry_day("2025-03-21") == "2025-01-21"


def test_the_tenor_expiry_is_the_one_nearest_30_days_inside_its_range():
    s = "2025-01-21"
    assert m.tenor_expiry(s, ["2025-02-21", "2025-03-21"]) == "2025-02-21"  # 31 days against 59
    assert m.tenor_expiry(s, ["2025-01-31", "2025-03-21"]) == "2025-03-21", "10 days is under the range"
    assert m.tenor_expiry(s, ["2025-01-31"]) is None


def chain(session: str, spot: float, vol: float, expiry: str, spread: float = 0.04) -> Chain:
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = []
    for k in range(50, 151, 1):
        for r in ("C", "P"):
            px = bs.price(spot, float(k), years, vol, r, 0.0)
            rows.append((float(k), r, round(max(px - spread / 2, 0.0), 4), round(px + spread / 2, 4)))
    return Chain(rows, session, expiry)


def test_the_atm_iv_reads_the_chain_vol_back():
    assert m.atm_iv(chain("2025-01-21", 100.0, 0.25, "2025-02-21")) == pytest.approx(0.25, abs=0.01)
    assert m.atm_iv(None) is None


def _series(start: str, n: int, value):
    d, out = date.fromisoformat(start), {}
    for i in range(n):
        while not cal.is_trading_day(d):
            d += timedelta(days=1)
        out[d.isoformat()] = value(i)
        d += timedelta(days=1)
    return out


def test_the_rank_places_the_session_before_entry_in_its_year():
    s = _series("2024-01-02", 300, lambda i: 0.20 + 0.10 * (i % 50) / 49)
    days = sorted(s)
    entry = days[-1]  # the reading before it is days[-2]
    want = 100.0 * (s[days[-2]] - 0.20) / 0.10
    assert m.iv_rank(s, entry) == pytest.approx(want)


def test_the_rank_needs_the_day_before_and_its_floor_of_readings():
    s = _series("2024-01-02", 300, lambda i: 0.2 + 0.001 * i)
    days = sorted(s)
    gone = {k: v for k, v in s.items() if k != days[-2]}
    assert m.iv_rank(gone, days[-1]) is None, "no reading the session before entry"
    thin = {k: v for i, (k, v) in enumerate(sorted(s.items())) if i % 2 or k == days[-2]}
    assert m.iv_rank(thin, days[-1]) is None, "under 200 readings in the year"
    assert m.iv_rank({k: 0.3 for k in s}, days[-1]) is None, "flat"


def test_a_report_inside_30_days_is_known_only_when_bracketed():
    reports = ["2024-10-25", "2025-01-30", "2025-04-24"]
    assert m.report_soon(reports, "2025-01-21") is True
    assert m.report_soon(reports, "2025-02-10") is False
    assert m.report_soon(["2025-01-30"], "2025-01-21") is None
    assert m.report_soon(None, "2025-01-21") is False, "a fund has none"


def test_a_wide_short_leg_is_not_sold():
    c = chain("2025-01-21", 100.0, 0.25, "2025-03-21", spread=1.0)
    assert m.open_legs(c, "put") == "short leg too wide"
    assert isinstance(m.open_legs(chain("2025-01-21", 100.0, 0.25, "2025-03-21"), "put"), list)


def test_a_put_that_decays_takes_its_target():
    exp, d = "2025-03-21", date(2025, 1, 21)
    path = []
    for i in range(30):
        while not cal.is_trading_day(d):
            d += timedelta(days=1)
        path.append((d.isoformat(), chain(d.isoformat(), 100.0 + 0.3 * i, 0.25, exp)))
        d += timedelta(days=1)
    t = m.trade("AAA", "put", exp, path)
    assert t["exit_kind"] == "target" and t["net"] > 0
    assert 100.0 * 80 < t["bp"] < 100.0 * 100, "cash-secured on a strike below the spot"
    assert t["delta"] > 0, "a short put is long delta"


# --------------------------------------------------------------------------- the rules

SPLIT = m.FILTER_RULE["split"]


def _cycles(start: str, end: str) -> list[str]:
    out, y, mo = [], int(start[:4]), int(start[5:7])
    while f"{y}-{mo:02d}" <= end:
        d = date(y, mo, 15)
        while d.weekday() != 4:
            d += timedelta(days=1)
        out.append(d.isoformat())
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return out


CYCLES = _cycles("2017-03", "2026-10")


def _entries(net, kept=lambda j, i: (i + j) % 3 == 0):
    """One entry per name, cycle and structure; `net(kept, entry, i, j)` gives its net."""
    out = []
    for i, c in enumerate(CYCLES):
        entry = m.entry_day(c)
        for j, sym in enumerate(m.NAMES):
            k = kept(j, i)
            for s in m.STRUCTURES:
                out.append({
                    "symbol": sym, "structure": s, "cycle": c, "entry": entry, "exit": c,
                    "exit_kind": "target", "credit": 100.0, "net": net(k, entry, i, j), "fees": 1.0,
                    "slippage": 1.0, "bp": 1000.0,
                    "days": 30, "delta": 0.0, "f0": 100.0, "f1": 100.0, "rank": 40.0 if k else 10.0,
                    "ranks": {"ivr30": k, "ivr50": k and j % 2 == 0, "ivr70": False},
                    "report_soon": False if sym in m.FUNDS else (i % 2 == 0),
                })  # fmt: skip
    return out


def _wobble(i, j):
    return ((i * 7 + j * 3) % 11 - 5) * 1.0


def _failing():
    """Every entry loses in design, so the bars leave the holdout unread; the holdout entries win."""
    return _entries(lambda k, e, i, j: (-20.0 if e < SPLIT else 40.0) + _wobble(i, j))


def _passing():
    return _entries(lambda k, e, i, j: (40.0 if k else 10.0) + _wobble(i, j))


def _doc(entries):
    rows = {a: m.entry_rows(ts, lambda _s: 0.02) for a, ts in m.arm_sets(entries).items()}
    doc = m.document(entries=entries, rows=rows, skips={}, dropped=[], market=MARKET)
    return {**doc, "inputs": {"paths": "x"}}, rows


def test_the_result_is_one_the_queue_can_record():
    doc, _ = _doc(_failing())
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(json.loads(json.dumps(doc, default=str)), rule) == []


def test_the_filter_reads_its_holdout_only_after_both_design_passes():
    good = {"kept": 200, "skipped": 400, "difference": 0.02, "t": 3.0}
    parts = {"design": good, "time_halves": {"first": good, "second": good},
             "name_halves": {"0": good, "1": good}, "holdout": good}  # fmt: skip
    assert m.filter_verdict(parts, True)["verdict"] == "pass"
    assert m.filter_verdict(parts, False)["holdout"]["verdict"] == "not read"
    one_half = {**parts, "name_halves": {"0": good, "1": {**good, "difference": -0.01}}}
    assert m.filter_verdict(one_half, True)["verdict"] == "fail", "both name-halves"
    one_time = {**parts, "time_halves": {"first": {**good, "difference": -0.01}, "second": good}}
    assert m.filter_verdict(one_time, True)["verdict"] == "fail", "both time-halves"
    thin = {**parts, "design": {**good, "kept": 99}}
    assert m.filter_verdict(thin, True)["verdict"] == "no verdict"
    lost = {**parts, "holdout": {**good, "difference": -0.01}}
    assert m.filter_verdict(lost, True)["verdict"] == "fail"


def test_a_pass_needs_both_rules():
    assert m.combine("pass", "pass") == "pass"
    assert m.combine("pass", "fail") == "fail" and m.combine("fail", "pass") == "fail"
    assert m.combine("no verdict", "pass") == "no verdict"


def test_each_case_of_the_why():
    nr = {"verdict": "not read"}
    said = m.explain("kit", "pass", {"verdict": "fail", "holdout": nr})
    assert "skipped" in said and "half" in said
    assert "holdout" in m.explain("kit", "pass", {"verdict": "fail", "holdout": {"verdict": "fail"}})
    assert m.explain("the design part failed on t", "fail", {"verdict": "pass", "holdout": nr}).startswith(
        "the bars failed"
    )
    said = m.explain("kit", "no verdict", {"verdict": "no verdict", "holdout": nr})
    assert "100" in said and "passed" not in said, "both no verdict: the filter's floor, never a pass"
    assert "no verdict" in m.explain(
        "tail short", "no verdict", {"verdict": "pass", "holdout": {"verdict": "pass"}}
    )
    assert "both" in m.explain("kit", "pass", {"verdict": "pass", "holdout": {"verdict": "pass"}})


def test_the_verdict_combines_the_filter_and_the_bars():
    doc, rows = _doc(_failing())
    block = kit_rule.evaluate(m.RULE, {a: rows[a] for a in m.ARMS})
    assert doc["verdict_bars_only"] == block["verdict"]
    for a in m.ARMS:
        assert doc["verdict"][a] == m.combine(block["verdict"][a], doc["filter"][a]["verdict"])
        assert doc["arms"][a]["verdict"] == doc["verdict"][a] and "\n" not in doc["arms"][a]["why"]


def test_kept_entries_clearly_above_the_skipped_pass_both_rules():
    doc, _ = _doc(_passing())
    for a in m.ARMS:
        assert doc["filter"][a]["verdict"] == "pass", doc["filter"][a]
        assert doc["verdict"][a] == "pass", doc["arms"][a]["why"]


def _worse_kept():
    """The kept entries earn, but less than the skipped: the bars' design passes, the filter's fails."""
    return _entries(lambda k, e, i, j: (15.0 if k else 40.0) + _wobble(i, j))


def test_a_filter_that_keeps_the_worse_entries_fails_bars_that_pass():
    doc, _ = _doc(_worse_kept())
    a = m.ARMS[0]
    assert doc["arms"][a]["parts"][0]["verdict"] == "pass" and doc["filter"][a]["verdict"] == "fail"
    assert doc["verdict"][a] == "fail" and "skipped" in doc["arms"][a]["why"]


def test_the_bars_holdout_waits_for_the_filters_design_pass():
    doc, rows = _doc(_worse_kept())
    for a in m.ARMS:
        assert (
            doc["arms"][a]["parts"][1]["verdict"] == "not read" and "bars" not in doc["arms"][a]["parts"][1]
        )
        assert doc["verdict_bars_only"][a] == "no verdict"
        assert doc["long_run"]["arms"][a]["left_out"]
    for a, b in doc["reported"]["beside"].items():
        assert b["holdout"] == {"entries": 0}, a
    for a, b in doc["reported"]["rule"]["arms"].items():
        assert all("bars" not in p for p in b["parts"][1:]), a
    assert all(r["date"] < SPLIT for r in m.trade_lines(doc, rows)[1:])


def test_good_friday_months_declare_one_expiry():
    assert m.is_monthly("2025-04-17") and not m.is_monthly("2025-04-18")
    months = [e[:7] for e in m.monthly_expiries()]
    assert len(months) == len(set(months)) and months[0] == "2016-03" and months[-1] == "2026-11"


def test_nothing_reported_shows_a_holdout_the_verdict_did_not_read():
    doc, _ = _doc(_failing())
    for a, b in doc["reported"]["beside"].items():
        assert b["holdout"] == {"entries": 0}, a
        assert all(y < SPLIT[:4] for y in b["years"]), a
        assert sum(s.get("entries", 0) for s in b["names"].values()) == b["design"].get("entries", 0), a
    for a in m.ARMS:
        assert doc["long_run"]["arms"][a]["left_out"], a


def test_a_holdout_the_verdict_read_is_reported_with_the_rest():
    doc, _ = _doc(_passing())
    a = m.ARMS[0]
    assert doc["reported"]["beside"][a]["holdout"]["entries"] > 0
    assert doc["long_run"]["arms"][a]["left_out"] == []
    assert doc["reported"]["planned_mde"][a]["mde"] is not None
    assert doc["reported"]["filter_without_reports"][a]["kept"] > 0
    rob = doc["reported"]["robustness"][a]
    assert set(rob) == {"cost_stress", "drawdown_range"}
    unknown = doc["reported"]["beside"][a]["report_not_known"]["entries"]
    assert unknown == 0, "every invented stock entry has its report known"


def test_the_robustness_report_reads_only_the_parts_the_verdict_read():
    doc, _ = _doc(_failing())
    for a in m.ARMS:
        n = doc["reported"]["beside"][a]["design"]["entries"]
        assert doc["reported"]["robustness"][a]["drawdown_range"].get("evidence_trades", n) <= n


def test_the_name_halves_are_the_suites_fixed_hash():
    halves = {robustness.name_half(s) for s in m.NAMES}
    assert halves == {0, 1}


def test_the_rows_file_holds_the_judged_arms_only():
    doc, rows = _doc(_failing())
    lines = m.trade_lines(doc, rows)
    head, rest = lines[0], lines[1:]
    assert head["inputs"] == doc["inputs"] and head["verdict_fill"] == "verdict"
    assert rest and all(r["date"] < SPLIT for r in rest), "no unread holdout row"
    assert {r["arm"] for r in rest} == set(m.ARMS)


@pytest.mark.parametrize("make", [_failing, _passing])
def test_compare_can_read_the_result_and_its_rows(make, tmp_path):
    from cherrypick.backtest.study import compare
    from cherrypick.backtest.study import rows as kit_rows

    doc, rows = _doc(make())
    (tmp_path / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(tmp_path, m.trade_lines(doc, rows), smoke=False)
    assert compare.load(tmp_path)["head"]["inputs"] == doc["inputs"]


def test_the_studies_board_reads_the_correction_log():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")  # not in backtest's own CI
    assert studyversion.corrections(Path(m.__file__)) == list(m.REPLAY_CORRECTIONS)


# --------------------------------------------------------------------------- the replay on a store


def _store(tmp_path, expiries: list[str], *, others: int = 0, step: float = 2.5):
    """An invented store of one name, AAA, its monthly paths from 66 days before each expiry, its
    vol swinging over the months so the rank moves; `others` extra expiries a session, which a keyed
    read skips and a scan would read."""
    db = tmp_path / "eod_chains.db"
    c = sqlite3.connect(db)
    c.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT NOT NULL, session TEXT NOT NULL, "
        "expiration TEXT NOT NULL, strike REAL NOT NULL, right TEXT NOT NULL, bid REAL, ask REAL, "
        "close REAL, volume REAL, bid_size REAL, ask_size REAL, "
        "PRIMARY KEY (symbol, session, expiration, strike, right))"
    )
    c.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT NOT NULL, expiration TEXT NOT NULL, start TEXT NOT NULL, "
        "through TEXT NOT NULL, status TEXT NOT NULL, sessions INTEGER NOT NULL DEFAULT 0, "
        "rows INTEGER NOT NULL DEFAULT 0, detail TEXT, fetched_at REAL NOT NULL, "
        "PRIMARY KEY (symbol, expiration, start, through))"
    )
    reqs = []
    for e in expiries:
        start = (date.fromisoformat(e) - timedelta(days=66)).isoformat()
        d, rows = date.fromisoformat(start), []
        while d.isoformat() <= e:
            if cal.is_trading_day(d):
                s = d.isoformat()
                vol = 0.25 + 0.10 * math.sin(d.toordinal() / 40.0)
                years = max((date.fromisoformat(e) - d).days, 1) / 365.0
                k = 60.0
                while k <= 140.0:
                    for r in ("C", "P"):
                        px = bs.price(100.0, k, years, vol, r, 0.0)
                        rows.append(("AAA", s, e, k, r, round(max(px - 0.01, 0.0), 4), round(px + 0.01, 4)))
                    k += step
                for x in range(others):
                    rows += [("AAA", s, f"2030-{x // 28 + 1:02d}-{x % 28 + 1:02d}", float(k), r, 1.0, 1.1)
                             for k in range(60, 141) for r in ("C", "P")]  # fmt: skip
            d += timedelta(days=1)
        c.executemany(
            "INSERT OR IGNORE INTO eod_chain_quotes (symbol, session, expiration, strike, right, bid, ask) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        c.execute(
            "INSERT INTO eod_chain_paths VALUES ('AAA', ?, ?, ?, 'complete', 1, 1, NULL, 0)", (e, start, e)
        )
        reqs.append({"symbol": "AAA", "expiration": e, "start": start, "through": e})
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_replay_ranks_each_entry_on_the_names_own_iv(tmp_path):
    inputs, db = _store(tmp_path, _cycles("2023-12", "2025-03"))
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item127-replay") as rep:
            entries, skips = m.trades(inputs, conn, rep, job="item127-replay", reports={}, names=("AAA",))
    finally:
        conn.close()
    ranked = sorted({t["entry"] for t in entries})
    first = min(
        json.loads((tmp_path / "path_requests.json").read_text())["requests"], key=lambda r: r["start"]
    )
    readings = cal.trading_days_between(date.fromisoformat(first["start"]), date.fromisoformat(ranked[0]))
    assert ranked and readings >= m.SPEC["ivr_min_readings"], "the floor of readings before the first rank"
    assert all(0.0 <= t["rank"] <= 100.0 for t in entries)
    assert all(t["ranks"]["ivr30"] == (t["rank"] >= 30) for t in entries)
    assert skips["put"].get("no IV rank", 0) > 0


def test_plan_then_a_smoke_and_a_study_write_their_files(tmp_path, monkeypatch):
    from cherrypick.backtest.study import longrun

    exps = _cycles("2023-12", "2025-03")
    (tmp_path / "vendor").mkdir()
    _store(tmp_path / "vendor", exps)
    db = tmp_path / "vendor" / "eod_chains.db"
    results = tmp_path / "results"
    results.mkdir()
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(m, "NAMES", ("AAA",))
    monkeypatch.setattr(m, "FUNDS", ())
    monkeypatch.setattr(m, "SPEC", {**m.SPEC, "first_expiry": exps[0], "last_expiry": exps[-1]})
    monkeypatch.setattr(m, "out_dir", lambda: results)
    monkeypatch.setattr(m, "chain_store", lambda: sqlite3.connect(db))
    monkeypatch.setattr(m, "fetch_reports", lambda names: {"source": "x", "failed": [], "dates": {}})
    monkeypatch.setattr(m, "rate_reader", lambda: lambda _s: 0.02)
    monkeypatch.setattr(m, "coverage", lambda entries: (entries, []))
    monkeypatch.setattr(longrun, "market_closes", lambda *a: {})
    assert m.main(["plan"]) == 0
    reqs = json.loads((results / "path_requests.json").read_text(encoding="utf-8"))["requests"]
    assert {(r["symbol"], r["expiration"]) for r in reqs} == {("AAA", e) for e in exps}
    assert all(
        r["start"] <= (date.fromisoformat(r["expiration"]) - timedelta(days=66)).isoformat() for r in reqs
    )
    monkeypatch.delenv(progress.ENV, raising=False)
    assert m.main(["study", "--smoke"]) == 0
    assert (results / "smoke.json").exists() and not (results / "trades.jsonl").exists()
    monkeypatch.delenv(progress.ENV, raising=False)  # each step is its own process in the queue
    assert m.main(["study"]) == 0
    doc = json.loads((results / "results.json").read_text(encoding="utf-8"))
    head = json.loads((results / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert head["inputs"] == doc["inputs"] and set(doc["verdict"]) == set(m.ARMS)
    assert doc["arms"][m.ARMS[0]]["n"] > 0, "the run judged entries"
    (prog,) = (tmp_path / "home").rglob("ivr_single_names_item127-study*.json")
    assert json.loads(prog.read_text(encoding="utf-8"))["state"] == "done"


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _store(tmp_path, _cycles("2024-01", "2024-03"), others=40, step=5.0)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item127-stall") as rep:
                m.trades(inputs, conn, rep, job="item127-stall", reports={}, names=("AAA",))
        finally:
            conn.close()
    guard.assert_quiet()


def test_a_filter_that_passes_on_losing_entries_fails_on_the_bars():
    doc, _ = _doc(_entries(lambda k, e, i, j: (-5.0 if k else -30.0) + _wobble(i, j)))
    a = m.ARMS[0]
    assert doc["filter"][a]["design"]["verdict"] == "pass" and doc["verdict_bars_only"][a] == "fail"
    assert doc["verdict"][a] == "fail" and doc["arms"][a]["why"].startswith("the bars failed")

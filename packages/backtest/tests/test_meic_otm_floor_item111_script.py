"""Item 111's script (meic_otm_floor_item111.py): invented sessions only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "meic_otm_floor_item111", Path(__file__).resolve().parents[1] / "scripts" / "meic_otm_floor_item111.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

#: A small bootstrap for the tests: the declared counts are for the run.
FAST = {**m.EFFICIENCY, "resamples": 300, "paired_draws": 200}
WINDOWS = {"design": ["2022-05-16", "2025-06-30"], "holdout": ["2025-07-01", "2026-10-12"]}


def _registry(**pm200) -> dict:
    base = {
        "_note": "a comment the arms drop",
        "enabled": False,
        "stop_trigger_ratio": 2.0,
        "per_side_stop_management": True,
        "min_call_otm_pct": 0.0001,
        "min_put_otm_pct": 0.0001,
        "wing_width_points": 10,
    }
    return {"profiles": {"pm-200": {**base, **pm200}, "control": {"enabled": True}}}


def _days(n: int) -> list[str]:
    d0 = date(2023, 1, 2)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _sessions(nets: list[float], fee: float = 5.0) -> dict[str, dict]:
    return {
        d: {"net": x, "fees": fee if x else 0.0, "trades": 1 if x else 0}
        for d, x in zip(_days(len(nets)), nets, strict=True)
    }


def _condors(arm: str, nets: list[float], width: float = 10.0, credit: float = 2.0) -> dict[str, list[dict]]:
    return {
        d: [{"arm": arm, "trade_date": d, "entry_time": f"{d} 14:00", "put_strike": 100.0,
             "call_strike": 110.0, "wing_width": width, "net_credit": credit, "quantity": 1}]
        for d, x in zip(_days(len(nets)), nets, strict=True)
        if x
    }  # fmt: skip


class _Rep:
    def split(self, *a, **k):
        pass

    def advance(self, *a, **k):
        pass


# --------------------------------------------------------------------------- the declaration's literals


def test_the_rules_are_complete():
    kit_rule.check_rule(m.RULE)
    assert set(m.EFFICIENCY) == {
        "min_sessions", "max_missing_share", "horizon", "resamples", "seed", "paired_draws",
        "paired_share", "pass_stress",
    }  # fmt: skip


def test_the_chain_smokes_then_runs_the_design_alone():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study-design"]
    assert m.CHAIN[0]["args"] == ["study", "--smoke"]
    assert m.CHAIN[1]["args"] == ["study", "--window", "design"]


def test_the_chain_is_one_the_queue_accepts():
    # The backtest package's CI does not install the orchestrator, and the orchestrator's tests do not
    # scan scripts' chains: this runs where both are installed, and queue-chain checks it again.
    studychain = pytest.importorskip("cherrypick.orchestrator.studychain")
    studychain.check(list(m.CHAIN), "CHAIN")


def test_the_chain_writes_where_the_script_reads():
    assert m.CHAIN[0]["output"].endswith("/" + m.result_path("smoke").name)
    assert m.CHAIN[1]["output"].endswith("/" + m.result_path("design").name)


def test_the_smoke_span_sits_inside_the_design_window():
    from cherrypick.backtest import settings

    lo, hi = settings.DEFAULTS["windows"]["design"]
    assert lo <= m.SMOKE_SPAN[0] < m.SMOKE_SPAN[1] <= hi


def test_the_floor_reasons_are_meics_own_words():
    # The study may not import MEIC, so it spells the refusal words; MEIC's source must still say them.
    paper = Path(__file__).resolve().parents[2] / "meic" / "src" / "cherrypick" / "meic" / "paper.py"
    source = paper.read_text(encoding="utf-8")
    for reason in m.FLOOR_REASONS:
        assert f'last_reason = "{reason}"' in source, reason


# --------------------------------------------------------------------------- the arms


def test_floor_is_n1_with_the_two_floors_and_nothing_else():
    p = m.study_registry(_registry())["profiles"]
    n1, floor = p["n1"], p["floor"]
    assert {k for k in set(n1) | set(floor) if n1.get(k) != floor.get(k)} == set(m.FLOORS)
    assert floor["min_call_otm_pct"] == 0.0035 and floor["min_put_otm_pct"] == 0.003
    assert n1["min_call_otm_pct"] == 0.0001 and n1["min_put_otm_pct"] == 0.0001
    assert n1["daily_ic_trade_target"] == 1 and n1["stop_resting"] is True
    assert (n1["paper_entry_window_start"], n1["entry_window_end"]) == ("14:00", "14:30")
    assert not any(k.startswith("_") for k in n1)
    assert p["floor-half"]["min_call_otm_pct"] == pytest.approx(0.00175)
    assert p["floor-1.5x"]["min_put_otm_pct"] == pytest.approx(0.0045)


@pytest.mark.parametrize("broken", [{"min_call_otm_pct": 0.0035}, {"min_put_otm_pct": 0.003}])
def test_the_guard_refuses_when_pm200_no_longer_holds_live_floors(broken):
    # The guard, shown to fire: put a floor back on pm-200 and n1 is no longer live's rule.
    with pytest.raises(SystemExit, match="would not be live's rule"):
        m.study_registry(_registry(**broken))


def test_the_guard_refuses_another_stop():
    with pytest.raises(SystemExit, match="no longer stops at 2.0x"):
        m.study_registry(_registry(stop_trigger_ratio=1.5))


class _Ran(Exception):
    def __init__(self, arms, kw):
        super().__init__("ran")
        self.arms, self.kw = arms, kw


#: The spec hashes the faked `current_hashes` gives each arm, as the study builds it "now".
HASHES = {a: f"h-{a}" for a in m.ARMS}
#: The params a stored run records: n1 with pm-200's own floors, floor with FLOORS, nothing else apart.
PARAMS = {
    "n1": {**m.DECLARED, "min_call_otm_pct": 0.0001, "min_put_otm_pct": 0.0001,
           "quarterly_expiry_min_call_otm_pct": 0.0067},
    "floor": {**m.DECLARED, "min_call_otm_pct": 0.0035, "min_put_otm_pct": 0.003,
              "quarterly_expiry_min_call_otm_pct": 0.0067},
    "floor-half": {**m.DECLARED, "min_call_otm_pct": 0.00175, "min_put_otm_pct": 0.0015,
                   "quarterly_expiry_min_call_otm_pct": 0.0067},
    "floor-1.5x": {**m.DECLARED, "min_call_otm_pct": 0.00525, "min_put_otm_pct": 0.0045,
                   "quarterly_expiry_min_call_otm_pct": 0.0067},
}  # fmt: skip


def _report(run_id="R1", window="design", span=None, hashes=None, module="meic", params=None) -> dict:
    """A stored run report in the runner's shape."""
    params = {**PARAMS, **(params or {})}
    return {
        "run_id": run_id, "module": module, "window": window, "span": list(span or WINDOWS[window]),
        "arms": {a: {"spec_hash": h, "spec": {"params": params.get(a, {})}}
                 for a, h in (hashes or HASHES).items()},
        "refused": {}, "sessions_requested": 0, "vix_fallback_sessions": 0,
    }  # fmt: skip


@pytest.fixture
def study_env(tmp_path, monkeypatch):
    """`cmd_study` with the settings, results dir, registry, spec hashing, store and stored reports
    faked, and the runner stopped where it is handed its arms."""
    monkeypatch.setattr(m._settings, "load", lambda _p: {"windows": WINDOWS})
    monkeypatch.setattr(m, "out_dir", lambda: tmp_path)
    # The script points MEIC at its registry through the environment; monkeypatch owns the variable so
    # it is restored after the test, whatever the script set.
    monkeypatch.setenv("MEIC_RISK_CONFIG", str(tmp_path / "unset.json"))
    monkeypatch.setattr(m, "point_meic_at_study_registry", lambda _w: None)
    monkeypatch.setattr(m, "current_hashes", lambda arms: {a: HASHES[a] for a in arms})
    monkeypatch.setattr(m, "store_gap", lambda _s, _span: 0.0)
    reports = {"D1": _report("D1")}
    monkeypatch.setattr(m, "stored_report", lambda rid: reports[rid])

    def run(_s, arms, _window, **kw):
        raise _Ran(arms, kw)

    monkeypatch.setattr(m.runner, "run", run)
    return SimpleNamespace(dir=tmp_path, reports=reports, monkeypatch=monkeypatch)


def _design(tmp: Path, word: str, other: str | None = None) -> None:
    doc = {
        "span": WINDOWS["design"],
        "run_id": "D1",
        "arms": {"floor": {"verdict": word}},
        "verdict": {"floor": other or word},
    }
    (tmp / "study-design.json").write_text(json.dumps(doc), encoding="utf-8")


def test_the_design_run_replays_every_arm_and_spends_nothing(study_env):
    with pytest.raises(_Ran) as ran:
        m.main(["study", "--window", "design"])
    assert ran.value.arms == ["n1", "floor", "floor-half", "floor-1.5x"]
    assert ran.value.kw["spend_holdout"] is False


@pytest.mark.parametrize("word,other", [(None, None), ("fail", None), ("pass", "fail")])
def test_the_holdout_is_refused_without_a_design_pass(study_env, capsys, word, other):
    # No design result, a failed one, and one that says pass in one table and fail in the other.
    if word:
        _design(study_env.dir, word, other)
    assert m.main(["study", "--window", "holdout"]) == 1
    assert "not read" in capsys.readouterr().out


def test_the_holdout_replays_the_floor_and_its_base_after_a_pass(study_env):
    _design(study_env.dir, "pass")
    with pytest.raises(_Ran) as ran:
        m.main(["study", "--window", "holdout"])
    assert ran.value.arms == ["floor", "n1"]
    assert ran.value.kw["spend_holdout"] is True


def test_the_smoke_runs_its_own_span(study_env):
    with pytest.raises(_Ran) as ran:
        m.main(["study", "--smoke"])
    assert (ran.value.kw["start"], ran.value.kw["end"]) == m.SMOKE_SPAN
    assert ran.value.kw["spend_holdout"] is False


def test_the_holdout_is_not_spent_on_specs_that_moved_since_the_design(study_env, capsys):
    _design(study_env.dir, "pass")
    study_env.reports["D1"] = _report("D1", hashes={**HASHES, "floor": "h-old"})
    assert m.main(["study", "--window", "holdout"]) == 1  # the runner is never reached
    assert "differ from the design run's specs" in capsys.readouterr().out


@pytest.mark.parametrize("window", ["design", "holdout"])
def test_a_thin_store_runs_nothing(study_env, capsys, window):
    _design(study_env.dir, "pass")
    study_env.monkeypatch.setattr(m, "store_gap", lambda _s, _span: 0.051)
    assert m.main(["study", "--window", window]) == 1  # the runner is never reached
    assert "the store lacks" in capsys.readouterr().out


def _finished(study_env, sessions: dict[str, dict[str, dict]], condors: list[dict], *, refusals=None,
              unreadable=()):  # fmt: skip
    """Let a command run past the runner: its run's session results and ledgers faked."""
    mp = study_env.monkeypatch
    mp.setattr(m, "session_rows", lambda _rid: sessions)
    read = {"rows": condors, "refusals": refusals or {}, "unfinished": [], "unreadable": list(unreadable)}
    mp.setattr(m, "ledger", lambda _d: read)
    mp.setattr(m, "rate_reader", lambda: lambda _d: 0.04)


@pytest.mark.parametrize(
    "report,why",
    [
        (_report("R9", module="flies"), "is not a meic design run"),
        (_report("R9", window="holdout"), "is not a meic design run"),
        (_report("R9", span=m.SMOKE_SPAN), "spans"),
        (_report("R9", params={"floor": {**PARAMS["floor"], "min_put_otm_pct": 0.004}}),
         "floor min_put_otm_pct"),
        (_report("R9", params={"n1": {**PARAMS["n1"], "min_call_otm_pct": 0.0035}}), "n1 min_call_otm_pct"),
        (_report("R9", params={"floor": {**PARAMS["floor"], "wing_width_points": 15}}), "also differ"),
        (_report("R9", params={a: {**PARAMS[a], "stop_trigger_ratio": 1.5} for a in ("n1", "floor")}),
         "n1 stop_trigger_ratio is 1.5"),
        (_report("R9", params={a: {**PARAMS[a], "entry_window_end": "15:00"} for a in m.ARMS}),
         "entry_window_end"),
        (_report("R9", params={"floor-half": {**PARAMS["floor-half"], "min_call_otm_pct": 0.002}}),
         "floor-half min_call_otm_pct"),
    ],
)  # fmt: skip
def test_from_run_refuses_a_run_that_is_not_this_studys(study_env, capsys, report, why):
    study_env.reports["R9"] = report
    assert m.main(["study", "--window", "design", "--from-run", "R9"]) == 1
    assert why in capsys.readouterr().out


def test_from_run_reads_the_holdout_only_after_a_design_pass(study_env, capsys):
    study_env.reports["H1"] = _report("H1", window="holdout", hashes={"floor": "h-floor", "n1": "h-n1"})
    assert m.main(["study", "--window", "holdout", "--from-run", "H1"]) == 1
    assert "the holdout is not read" in capsys.readouterr().out


def test_from_run_holdout_needs_the_specs_the_design_passed(study_env, capsys):
    _design(study_env.dir, "pass")
    study_env.reports["H1"] = _report("H1", window="holdout", hashes={"floor": "h-later", "n1": "h-n1"})
    assert m.main(["study", "--window", "holdout", "--from-run", "H1"]) == 1
    assert "floor is not the spec the design passed" in capsys.readouterr().out


def test_from_run_holdout_ignores_todays_config(study_env, monkeypatch):
    # The holdout run matches the design's recorded specs; today's config has moved since (any edit
    # to meic.json moves every hash). The stored run is still read.
    _design(study_env.dir, "pass")
    study_env.reports["H1"] = _report("H1", window="holdout", hashes={"floor": "h-floor", "n1": "h-n1"})
    monkeypatch.setattr(m, "current_hashes", lambda arms: {a: "h-today" for a in arms})
    days = m.trading_days(tuple(WINDOWS["holdout"]))[:3]
    sessions = {a: {d: {"net": 10.0, "fees": 1.0, "trades": 1} for d in days} for a in ("n1", "floor")}
    _finished(study_env, sessions, [])
    assert m.main(["study", "--window", "holdout", "--from-run", "H1"]) == 0


def _trading_window(study_env, n: int) -> list[str]:
    """Point the design window at `n` trading days and return them."""
    days = m.trading_days(("2023-01-03", "2023-12-29"))[:n]
    windows = {**WINDOWS, "design": [days[0], days[-1]]}
    study_env.monkeypatch.setattr(m._settings, "load", lambda _p: {"windows": windows})
    study_env.reports["R3"] = _report("R3", span=(days[0], days[-1]))
    return days


def _book_sessions(days: list[str], skip: set[str]) -> tuple[dict, list[dict]]:
    rng = random.Random(7)
    nets = {d: (200.0 if rng.random() < 0.7 else -300.0) for d in days}
    sessions = {
        "n1": {d: {"net": nets[d], "fees": 5.0, "trades": 1} for d in days},
        "floor": {d: ({"net": 0.0, "fees": 0.0, "trades": 0} if d in skip else
                      {"net": nets[d], "fees": 5.0, "trades": 1}) for d in days},
    }  # fmt: skip
    condors = [
        {"arm": a, "trade_date": d, "entry_time": f"{d} 14:00", "put_strike": 1.0, "call_strike": 2.0,
         "wing_width": 10.0, "net_credit": 2.0, "quantity": 1}
        for a in ("n1", "floor") for d in days if sessions[a][d]["trades"]
    ]  # fmt: skip
    return sessions, condors


def _from_run_doc(study_env) -> dict:
    assert m.main(["study", "--window", "design", "--from-run", "R3"]) == 0
    return json.loads((study_env.dir / "study-design.json").read_text(encoding="utf-8"))


def test_the_coverage_rule_reaches_the_verdict(study_env):
    # 120 trading days in the window, results on 108 of them: 10% missing, so no verdict for that alone.
    days = _trading_window(study_env, 120)
    sessions, condors = _book_sessions(days[:108], skip=set())
    _finished(study_env, sessions, condors)
    doc = _from_run_doc(study_env)
    assert doc["coverage"]["judged"] == 108 and doc["coverage"]["trading_days"] == 120
    assert doc["verdict"] == {"floor": "no verdict"}
    assert "trading days not judged" in doc["arms"]["floor"]["why"]


def test_an_unreadable_ledger_reaches_the_verdict(study_env):
    days = _trading_window(study_env, 120)
    sessions, condors = _book_sessions(days, skip=set())
    _finished(study_env, sessions, condors, unreadable=["2023-03-01.db"])
    doc = _from_run_doc(study_env)
    assert doc["verdict"] == {"floor": "no verdict"}
    assert "unreadable ledgers" in doc["arms"]["floor"]["why"]


def test_a_full_window_is_judged(study_env):
    days = _trading_window(study_env, 120)
    sessions, condors = _book_sessions(days, skip=set(days[::9]))
    _finished(study_env, sessions, condors)
    doc = _from_run_doc(study_env)
    assert doc["coverage"]["missing_share"] == 0.0
    assert doc["verdict"]["floor"] in ("pass", "fail")
    assert doc["spec_hashes"] == HASHES
    assert doc["quarterly_call_floor"] == 0.0067


def _smoke(study_env, sessions, condors, refusals):
    _finished(study_env, sessions, condors, refusals=refusals)
    study_env.monkeypatch.setattr(m.runner, "run", lambda *_a, **_k: _report("S1", span=m.SMOKE_SPAN))
    code = m.main(["study", "--smoke"])
    return code, json.loads((study_env.dir / "smoke.json").read_text(encoding="utf-8"))


def _smoke_book():
    """Three smoke sessions: the floor skips the second (it binds), every arm enters somewhere."""
    days = _days(3)
    sessions = {a: {d: {"net": 10.0, "fees": 1.0, "trades": 1} for d in days} for a in m.ARMS}
    sessions["floor"][days[1]] = {"net": 0.0, "fees": 0.0, "trades": 0}
    condors = [
        c for a in m.ARMS for d, v in _condors(a, [10.0] * 3).items() for c in v if sessions[a][d]["trades"]
    ]
    return sessions, condors


def test_a_smoke_where_the_floor_binds_passes(study_env):
    sessions, condors = _smoke_book()
    code, doc = _smoke(study_env, sessions, condors, {"floor": {"call_otm_below_floor": 4}})
    assert code == 0 and doc["floor_binds"] and doc["arms_never_entered"] == []


def test_a_smoke_fails_when_the_floor_never_binds(study_env):
    sessions, condors = _smoke_book()
    code, doc = _smoke(study_env, sessions, condors, {})  # entries moved, but no floor refusal recorded
    assert code == 1 and not doc["floor_binds"]


def test_a_smoke_fails_when_n1_never_enters_but_not_for_a_neighbor(study_env):
    sessions, condors = _smoke_book()
    days = _days(3)
    sessions["floor-1.5x"] = {d: {"net": 0.0, "fees": 0.0, "trades": 0} for d in days}
    kept = [c for c in condors if c["arm"] != "floor-1.5x"]
    code, doc = _smoke(study_env, sessions, kept, {"floor": {"call_otm_below_floor": 4}})
    assert code == 0 and doc["arms_never_entered"] == ["floor-1.5x"]  # a neighbor's empty never fails it
    sessions["n1"] = {d: {"net": 0.0, "fees": 0.0, "trades": 0} for d in days}
    kept = [c for c in kept if c["arm"] != "n1"]
    code, _doc = _smoke(study_env, sessions, kept, {"floor": {"call_otm_below_floor": 4}})
    assert code == 1


def test_coverage_counts_trading_days_not_requested_sessions():
    # 2024-07-01..05: four trading days (the 4th is a holiday). Two judged, so half are missing; a
    # stored holiday never makes up for a missing day.
    cover = m.coverage(("2024-07-01", "2024-07-05"), ["2024-07-01", "2024-07-02", "2024-07-04"], [])
    assert cover == {
        "trading_days": 4, "judged": 2, "missing_share": 0.5, "off_calendar": ["2024-07-04"], "unreadable": []
    }  # fmt: skip


def test_the_result_file_holds_no_bare_infinity_or_nan():
    doc = {"a": float("inf"), "b": [1.0, float("-inf")], "c": {"d": 2.0, "e": float("nan")}}
    assert m.finite(doc) == {"a": "inf", "b": [1.0, "-inf"], "c": {"d": 2.0, "e": None}}
    json.loads(json.dumps(m.finite(doc), allow_nan=False))


def test_read_design(tmp_path):
    f = tmp_path / "d.json"
    assert m.read_design(tuple(WINDOWS["design"]), f) is None  # absent
    f.write_text("{not json", encoding="utf-8")
    assert m.read_design(tuple(WINDOWS["design"]), f) is None  # corrupt
    f.write_text(json.dumps({"span": ["2024-06-03", "2024-06-14"]}), encoding="utf-8")
    assert m.read_design(tuple(WINDOWS["design"]), f) is None  # another span
    f.write_text(json.dumps({"span": WINDOWS["design"], "smoke": True}), encoding="utf-8")
    assert m.read_design(tuple(WINDOWS["design"]), f) is None  # a smoke is never a design
    f.write_text(json.dumps({"span": WINDOWS["design"], "verdict": {"floor": "pass"}}), encoding="utf-8")
    assert m.read_design(tuple(WINDOWS["design"]), f)["verdict"] == {"floor": "pass"}


# --------------------------------------------------------------------------- reading the run


def _ledger(path: Path, rows: list[tuple], attempts: list[tuple], *, ok: bool = True) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (arm TEXT, trade_date TEXT, entry_time TEXT, put_strike REAL,"
        " call_strike REAL, wing_width REAL, net_credit REAL, quantity INTEGER, put_stop_cost REAL,"
        " call_stop_cost REAL)"
    )
    conn.execute("CREATE TABLE entry_attempts (arm TEXT, block_detail TEXT)")
    conn.executemany("INSERT INTO ic_trades VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.executemany("INSERT INTO entry_attempts VALUES (?,?)", attempts)
    conn.commit()
    conn.close()
    if ok:
        path.with_suffix(".ok.json").write_text("{}", encoding="utf-8")


def test_the_ledger_reads_finished_sessions_only(tmp_path):
    trade = ("floor", "2024-06-04", "2024-06-04 14:13", 5265.0, 5300.0, 10.0, 2.0, 1, None, 3.1)
    _ledger(tmp_path / "2024-06-04.db", [trade],
            [("floor", "call_otm_below_floor"), ("floor", "call_otm_below_floor"),
             ("floor", "put_otm_below_floor"), ("n1", "outside_entry_window")])  # fmt: skip
    # A refused session's partial ledger: no marker, never read.
    _ledger(tmp_path / "2024-06-05.db", [trade], [("floor", "call_otm_below_floor")], ok=False)
    # A marked ledger without MEIC's tables is unreadable: named apart, never fatal, nothing kept from it.
    sqlite3.connect(tmp_path / "2024-06-06.db").close()
    (tmp_path / "2024-06-06.ok.json").write_text("{}", encoding="utf-8")
    read = m.ledger(tmp_path)
    assert [(r["arm"], r["trade_date"], r["call_stop_cost"]) for r in read["rows"]] == [
        ("floor", "2024-06-04", 3.1)
    ]
    assert read["refusals"] == {"floor": {"call_otm_below_floor": 2, "put_otm_below_floor": 1}}
    assert read["unfinished"] == ["2024-06-05.db"]
    assert read["unreadable"] == ["2024-06-06.db"]


def test_series_counts_a_session_without_an_entry_at_zero():
    days = _days(3)
    rows = m.series({days[0]: {"net": 50.0, "fees": 4.0, "trades": 1}}, _condors("n1", [50.0]), days)
    assert [r["net"] for r in rows] == [50.0, 0.0, 0.0]
    assert [r["bp"] for r in rows] == [800.0, 0.0, 0.0]
    assert [r["trades"] for r in rows] == [1, 0, 0]


def test_compare_entries():
    days = _days(4)
    base = {days[0]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}],
            days[1]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}],
            days[2]: [{"entry_time": "14:00", "put_strike": 1, "call_strike": 2}]}  # fmt: skip
    floor = {days[0]: base[days[0]], days[2]: [{"entry_time": "14:07", "put_strike": 0, "call_strike": 3}],
             days[3]: [{"entry_time": "14:20", "put_strike": 0, "call_strike": 3}]}  # fmt: skip
    assert m.compare_entries(floor, base, days) == {
        "same": 1, "skipped": 1, "moved": 1, "only_floor": 1, "neither": 0
    }  # fmt: skip


def test_floor_binds_needs_a_refusal_and_a_changed_entry():
    on = {"floor_refusals": {"put_otm_below_floor": 3}, "entries_vs_n1": {"skipped": 1, "moved": 0}}
    assert m.floor_binds({"arms": {"floor": on}})
    assert not m.floor_binds({"arms": {"floor": {**on, "floor_refusals": {}}}})
    assert not m.floor_binds({"arms": {"floor": {**on, "entries_vs_n1": {"same": 10}}}})
    assert not m.floor_binds({"arms": {}})


# --------------------------------------------------------------------------- the measures


def test_ratio_and_path_efficiency():
    assert m.ratio(10.0, 100.0) == pytest.approx(0.1)
    assert m.ratio(10.0, 0.0) == float("inf")  # earns and never falls
    assert m.ratio(0.0, 0.0) is None
    assert m.ratio(10.0, None) is None
    assert m.path_efficiency([]) is None
    assert m.path_efficiency([10.0, 10.0]) == (10.0, float("inf"))
    assert m.path_efficiency([0.0, 0.0]) == (0.0, None)
    assert m.path_efficiency([10.0, -20.0, 10.0]) == (0.0, pytest.approx(0.0))
    assert m.path_efficiency([30.0, -10.0, 10.0]) == (10.0, pytest.approx(10.0 / 10.0))


def test_net_over_bp():
    rows = [{"net": 20.0, "bp": 800.0}, {"net": 0.0, "bp": 0.0}, {"net": -10.0, "bp": 800.0}]
    assert m.net_over_bp(rows) == pytest.approx(10.0 / 1600.0)
    assert m.net_over_bp([{"net": 0.0, "bp": 0.0}]) is None


def test_a_path_that_does_not_earn_never_wins():
    # Mean over drawdown reads a deeper loss as less negative: -51 over 1000 beats -1 over 10 as a
    # ratio, which would credit the worse path. `better` refuses it.
    assert not m.better((-51.0, -0.051), (-1.0, -0.1), tie=True)
    assert not m.better((-1.0, -0.1), (-51.0, -0.051), tie=True)
    assert m.better((5.0, 0.01), (-1.0, -0.1), tie=False)
    assert not m.better((5.0, 0.01), (5.0, 0.01), tie=False)
    assert m.better((5.0, 0.01), (5.0, 0.01), tie=True)
    assert m.better((5.0, float("inf")), (5.0, 0.5), tie=False)
    assert not m.better((None, None), (5.0, 0.5), tie=True)


def test_paired_share_is_seeded_and_strict():
    rng = random.Random(3)
    a = [rng.gauss(60, 100) for _ in range(150)]
    assert m.paired_share(a, a, FAST)["share"] == 0.0  # a tie never counts as a win
    one, two = m.paired_share(a, [x - 50 for x in a], FAST), m.paired_share(a, [x - 50 for x in a], FAST)
    assert one == two and one["share"] == 1.0
    with pytest.raises(ValueError):
        m.paired_share(a, a[:-1], FAST)


def test_sizing_needs_a_capital():
    block = {"own": {"efficiency": {"drawdown_p99": 2000.0}}}
    assert m.sizing(block, None) is None
    assert m.sizing(block, 10_000.0) == {"dd_share": 0.3, "condors": 1}
    assert m.sizing({"own": {"efficiency": {"insufficient": True}}}, 10_000.0)["condors"] == 0


# --------------------------------------------------------------------------- the verdict, check by check


def _eff(mean: float, dd: float) -> dict:
    return {"n": 200, "mean_net": mean, "drawdown_p99": dd, "mean_over_dd": mean / dd}


def _blocks():
    """A floor that passes every check against its base: less drawdown, more per unit of it."""
    floor = {
        "own": {"n": 200, "sessions_entered": 180, "mean_net": 10.0, "net_over_bp": 0.02,
                "cost_stress": {"survives": True},
                "efficiency": _eff(10.0, 100.0)},
        "paired": {"share": 0.99},
        "halves": {"first": _eff(10.0, 100.0), "second": _eff(10.0, 100.0)},
    }  # fmt: skip
    base = {
        "own": {"n": 200, "sessions_entered": 200, "mean_net": 12.0, "net_over_bp": 0.01,
                "cost_stress": {"survives": True},
                "efficiency": _eff(12.0, 200.0)},
        "halves": {"first": _eff(12.0, 200.0), "second": _eff(12.0, 200.0)},
    }  # fmt: skip
    return floor, base


def test_the_reference_blocks_pass():
    floor, base = _blocks()
    out = m.judge(floor, base, FAST, halves=True, cover=None)
    assert out["verdict"] == "pass", out["checks"]


def _break(check: str, floor: dict, base: dict) -> None:
    if check == "efficiency_at_least_n1":
        base["own"]["efficiency"] = _eff(12.0, 80.0)  # n1 more efficient, its drawdown still deeper
        base["own"]["efficiency"]["drawdown_p99"] = 150.0
    elif check == "drawdown_below_n1":
        floor["own"]["efficiency"] = _eff(30.0, 250.0)  # more efficient, but a deeper drawdown
    elif check == "paired_share_at_bar":
        floor["paired"]["share"] = 0.94
    elif check == "net_over_bp_at_least_n1":
        floor["own"]["net_over_bp"] = 0.009
    elif check == "own_mean_positive":
        floor["own"]["mean_net"] = 0.0
    elif check == "own_survives_fee_stress":
        floor["own"]["cost_stress"]["survives"] = False
    elif check == "efficiency_at_least_n1_each_half":
        floor["halves"]["second"] = _eff(1.0, 100.0)


@pytest.mark.parametrize(
    "check",
    [
        "efficiency_at_least_n1", "drawdown_below_n1", "paired_share_at_bar", "net_over_bp_at_least_n1",
        "own_mean_positive", "own_survives_fee_stress", "efficiency_at_least_n1_each_half",
    ],
)  # fmt: skip
def test_each_judged_check_fails_the_verdict_alone(check):
    # Every check, shown to fail: break it alone and the verdict turns, with only that check false.
    floor, base = _blocks()
    _break(check, floor, base)
    out = m.judge(floor, base, FAST, halves=True, cover=None)
    assert out["verdict"] == "fail"
    assert [k for k, v in out["checks"].items() if not v] == [check]


def test_a_hair_below_is_not_rounded_into_a_tie():
    floor, base = _blocks()
    base["own"]["efficiency"] = {**_eff(10.0, 100.0), "drawdown_p99": 120.0}
    base["own"]["efficiency"]["mean_over_dd"] = 0.1 + 1e-9
    assert not m.judge(floor, base, FAST, halves=True, cover=None)["checks"]["efficiency_at_least_n1"]


def test_the_holdout_is_judged_without_halves():
    floor, base = _blocks()
    _break("efficiency_at_least_n1_each_half", floor, base)
    out = m.judge(floor, base, FAST, halves=False, cover=None)
    assert "efficiency_at_least_n1_each_half" not in out["checks"]
    assert out["verdict"] == "pass"


def _cover(missing: float, unreadable=()) -> dict:
    return {"trading_days": 200, "judged": 200, "missing_share": missing, "unreadable": list(unreadable)}


def test_thin_or_unreadable_windows_are_no_verdict():
    floor, base = _blocks()
    assert m.judge(floor, base, FAST, halves=True, cover=_cover(0.05))["verdict"] == "pass"
    assert m.judge(floor, base, FAST, halves=True, cover=_cover(0.051))["verdict"] == "no verdict"
    assert m.judge(floor, base, FAST, halves=True, cover=_cover(0.0, ["x.db"]))["verdict"] == "no verdict"
    floor["own"]["n"] = 99
    assert m.judge(floor, base, FAST, halves=True, cover=None)["verdict"] == "no verdict"


# --------------------------------------------------------------------------- the whole read


def _analyze(base_nets, floor_nets, rule=FAST, window="design", rate=lambda d: 0.04):
    days = _days(len(base_nets))
    per_arm = {"n1": _sessions(base_nets), "floor": _sessions(floor_nets)}
    condors = {"n1": _condors("n1", base_nets), "floor": _condors("floor", floor_nets)}
    return m.analyze(window, (days[0], days[-1]), per_arm, condors, {"floor": {"call_otm_below_floor": 7}},
                     rate, None, _Rep(), rule, cover=None)  # fmt: skip


def _book(n: int, seed: int) -> list[float]:
    rng = random.Random(seed)
    return [200.0 if rng.random() < 0.7 else -300.0 for _ in range(n)]


def test_a_floor_that_skips_only_losing_days_passes():
    base = _book(240, 11)
    # The floor skips every fourth losing session and keeps every other trade as it was.
    floor, losses = [], 0
    for x in base:
        losses += x < 0
        floor.append(0.0 if x < 0 and losses % 4 == 0 else x)
    out = _analyze(base, floor)
    v = out["arms"]["floor"]
    assert v["verdict"] == "pass", v["checks"]
    assert out["verdict"] == {"floor": "pass"}
    assert v["floor_refusals"] == {"call_otm_below_floor": 7}
    assert v["entries_vs_n1"]["skipped"] == sum(1 for b, f in zip(base, floor, strict=True) if b and not f)
    assert set(out["kit_bars_reported"]["verdict"]) == {"n1", "floor"}
    assert "verdict" not in out["arms"]["n1"]


def test_a_floor_that_skips_winning_days_fails():
    base = _book(240, 12)
    floor = [0.0 if x > 0 and i % 3 == 0 else x for i, x in enumerate(base)]
    v = _analyze(base, floor)["arms"]["floor"]
    assert v["verdict"] == "fail"
    assert not v["checks"]["efficiency_at_least_n1"]


def test_a_missing_bill_leaves_the_verdict_standing():
    def no_rate(_d):
        raise m.NoRate("no Treasury 3-month yield")

    base = _book(240, 15)
    out = _analyze(base, base, rate=no_rate)
    assert out["kit_bars_reported"] == {"unavailable": "no Treasury 3-month yield"}
    assert out["verdict"]["floor"] in ("pass", "fail")


def test_the_reference_params_are_the_studys_own():
    # PARAMS is what the tests treat as this study's pair: hold it to study_registry's own build.
    built = m.study_registry(_registry())["profiles"]
    for a, p in PARAMS.items():
        assert {k: built[a].get(k) for k in m.DECLARED} == {k: p[k] for k in m.DECLARED}, a
        assert {k: built[a][k] for k in m.FLOORS} == pytest.approx({k: p[k] for k in m.FLOORS}), a
    assert m.arm_problems(_report("R0"), list(m.ARMS)) == []
    assert m.arm_problems(_report("R0"), ["floor", "n1"]) == []


def _store(path: Path, rows: list[tuple]) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE vendor_sessions (symbol TEXT, trade_date TEXT, status TEXT)")
    conn.execute("CREATE TABLE daily_closes (symbol TEXT, trade_date TEXT, close REAL)")
    for d, close in rows:
        conn.execute("INSERT INTO vendor_sessions VALUES ('SPX', ?, ?)", (d, m.store.COMPLETE))
        if close is not None:
            conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, ?)", (d, close))
    conn.commit()
    conn.close()


def test_store_gap_counts_a_session_without_a_close_as_missing(tmp_path, monkeypatch):
    db = tmp_path / "SPX-60s.db"
    monkeypatch.setattr(m.store, "db_path", lambda *_a: db)
    span = ("2024-07-01", "2024-07-05")  # four trading days
    assert m.store_gap({}, span) == 1.0 and not db.exists()  # absent: all gap, never created
    _store(db, [("2024-07-01", 5000.0), ("2024-07-02", 5010.0), ("2024-07-03", None), ("2024-07-05", 5020.0)])
    assert m.store_gap({}, span) == pytest.approx(0.25)  # 07-03 has no close, so the runner refuses it


def test_a_nan_figure_is_no_verdict_not_a_silent_fail():
    floor, base = _blocks()
    floor["own"]["efficiency"]["mean_over_dd"] = float("nan")
    out = m.judge(floor, base, FAST, halves=True, cover=None)
    assert out["verdict"] == "no verdict" and "not a number" in out["why"]


def test_a_design_from_run_needs_every_declared_arm(study_env, capsys):
    report = _report("R8")
    del report["arms"]["floor-half"]
    study_env.reports["R8"] = report
    assert m.main(["study", "--window", "design", "--from-run", "R8"]) == 1
    assert "records no spec for ['floor-half']" in capsys.readouterr().out


@pytest.mark.parametrize("dirname", ["plain", "data #2 %41"])
def test_store_gap_refuses_rather_than_crashes(tmp_path, monkeypatch, dirname):
    folder = tmp_path / dirname
    folder.mkdir()
    db = folder / "SPX-60s.db"
    monkeypatch.setattr(m.store, "db_path", lambda *_a: db)
    span = ("2024-07-01", "2024-07-05")
    db.write_bytes(b"")  # an interrupted fetch: the file exists, its tables do not
    assert m.store_gap({}, span) == 1.0
    db.unlink()
    _store(
        db, [("2024-07-01", 5000.0), ("2024-07-02", 5010.0), ("2024-07-03", 5005.0), ("2024-07-05", 5020.0)]
    )
    assert m.store_gap({}, span) == 0.0  # a path with URI characters still opens the right file


def test_has_nan_reads_every_number():
    assert m.has_nan({"a": [1.0, {"b": float("nan")}]})
    assert not m.has_nan({"a": [1, 2.0, None, "x", True], "b": {"c": float("inf")}})

"""The research queue (orchestrator/researchqueue.py): what a row may run, when it may start, and what
a run leaves behind.

The allow-list is the safety property -- the supervisor runs these as a service with the broker
credentials in reach -- so each refusal is pinned. The clock, the calendar, the spawn and the
notification are injected; no real process runs.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

import pytest

from cherrypick.orchestrator import researchqueue as rq

ET = rq.ET
PY = "python"


def _weekday(d: date) -> bool:
    return d.weekday() < 5


def _at(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=ET)


@pytest.fixture(autouse=True)
def no_backtest_read(monkeypatch):
    """No test spawns the backtest to ask where its stores live; the store check's own tests pass one."""
    monkeypatch.setattr(rq, "backtest_stores", lambda: None)
    monkeypatch.setattr(rq, "_vendor_licence", lambda: None)  # unknown, never ended: no subprocess


@pytest.fixture
def files(tmp_path):
    req = tmp_path / "requests.json"
    req.write_text(json.dumps({"requests": []}), encoding="utf-8")
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    (root / "packages").mkdir()
    (root / "scripts" / "study.py").write_text("print('{}')\n", encoding="utf-8")
    (root / "scripts" / "draft.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "loose.py").write_text("print(1)\n", encoding="utf-8")
    return {"req": req, "root": root, "tmp": tmp_path}


def _tracked(root: Path, p: Path) -> bool:
    return p.name == "study.py"  # draft.py is present but never committed


# --- the allow-list -----------------------------------------------------------------------------


def test_a_fetch_builds_its_own_command_bounded_by_its_stop_by(files):
    argv = rq.build_argv(
        "fetch-chains", {"requests": str(files["req"]), "workers": 3}, PY, "2026-10-26T18:30"
    )
    assert argv == [PY, "-m", "cherrypick.backtest", "fetch-chains", "--requests", str(files["req"])] + [
        "--workers",
        "3",
        "--stop-by",
        "2026-10-26T18:30",
    ]


def test_a_path_fetch_needs_the_vendor_session_and_is_bounded_by_its_stop_by(files):
    argv = rq.build_argv("fetch-chain-paths", {"requests": str(files["req"])}, PY, "2026-10-28T18:30")
    assert argv == [PY, "-m", "cherrypick.backtest", "fetch-chain-paths", "--requests", str(files["req"])] + [
        "--workers",
        "3",
        "--stop-by",
        "2026-10-28T18:30",
    ]
    assert rq.KINDS["fetch-chain-paths"] == ((rq.THETADATA,), True)
    row = {"kind": "fetch-chain-paths", "args": json.dumps({"requests": "req.json"})}
    out = rq.result_of(row, {"complete": 2}, Path("q.log"))
    assert out["input"] == "req.json" and out["store"] == "backtest eod_chains.db"


def test_a_sample_fetch_takes_a_bounded_whole_limit_on_the_chain_fetches_only(files):
    # #1072: a smoke row's sample fetch is the same fetch with `--limit`.
    argv = rq.build_argv("fetch-chain-paths", {"requests": str(files["req"]), "limit": 20}, PY)
    assert argv[-2:] == ["--limit", "20"]
    for bad in (0, -1, 2.5, "20", True, rq.MAX_LIMIT + 1):
        with pytest.raises(rq.Refused, match="limit"):
            rq.build_argv("fetch-chain-paths", {"requests": str(files["req"]), "limit": bad}, PY)
    with pytest.raises(rq.Refused, match="takes no 'limit'"):
        rq.build_argv("fetch-intraday-chains", {"requests": str(files["req"]), "limit": 5}, PY)


def test_an_intraday_chain_fetch_takes_requests_needs_the_vendor_session_and_is_bounded(files):
    argv = rq.build_argv("fetch-intraday-chains", {"requests": str(files["req"])}, PY, "2026-11-02T18:30")
    cmd = [PY, "-m", "cherrypick.backtest", "fetch-intraday-chains", "--requests", str(files["req"])]
    assert argv == [*cmd, "--workers", "3", "--stop-by", "2026-11-02T18:30"]
    assert rq.KINDS["fetch-intraday-chains"] == ((rq.THETADATA,), True)
    row = {"kind": "fetch-intraday-chains", "args": json.dumps({"requests": "req.json"})}
    out = rq.result_of(row, {"complete": 2}, Path("q.log"))
    assert out["input"] == "req.json" and out["store"] == "backtest intraday_chains.db"


def test_an_addon_weeklies_fetch_takes_requests_needs_the_vendor_session_and_is_bounded(files):
    argv = rq.build_argv("fetch-addon-weeklies", {"requests": str(files["req"])}, PY, "2026-11-02T18:30")
    cmd = [PY, "-m", "cherrypick.backtest", "fetch-addon-weeklies", "--requests", str(files["req"])]
    assert argv == [*cmd, "--workers", "3", "--stop-by", "2026-11-02T18:30"]
    assert rq.KINDS["fetch-addon-weeklies"] == ((rq.THETADATA,), True)
    row = {"kind": "fetch-addon-weeklies", "args": json.dumps({"requests": "req.json"})}
    out = rq.result_of(row, {"complete": 2}, Path("q.log"))
    assert out["input"] == "req.json" and out["store"] == "backtest addon_weeklies.db"


def test_an_open_interest_fetch_takes_a_plan_needs_the_vendor_session_and_is_bounded(files):
    argv = rq.build_argv("fetch-oi", {"plan": str(files["req"])}, PY, "2026-11-02T18:30")
    assert argv == [PY, "-m", "cherrypick.backtest", "fetch-oi", "--plan", str(files["req"])] + [
        "--workers",
        "3",
        "--stop-by",
        "2026-11-02T18:30",
    ]
    assert rq.KINDS["fetch-oi"] == ((rq.THETADATA,), True)
    row = {"kind": "fetch-oi", "args": json.dumps({"plan": "plan.json"})}
    out = rq.result_of(row, {"complete": 2}, Path("q.log"))
    assert out["input"] == "plan.json" and out["store"] == "backtest open_interest.db"
    flow = rq.result_of({"kind": "fetch-flow", "args": "{}"}, {}, Path("q.log"))
    assert flow["store"] == "backtest flow store"


def test_a_stock_minute_fetch_takes_symbols_and_a_span_needs_the_vendor_session_and_is_bounded():
    args = {"symbols": ["TQQQ", "SOXL"], "from": "2021-01-04", "to": "2026-12-08"}
    argv = rq.build_argv("fetch-stock-minutes", args, PY, "2026-11-02T18:30")
    assert argv == [PY, "-m", "cherrypick.backtest", "fetch-stock-minutes", "--symbols", "TQQQ,SOXL"] + [
        "--from", "2021-01-04", "--to", "2026-12-08", "--workers", "2", "--stop-by", "2026-11-02T18:30",
    ]  # fmt: skip
    assert rq.KINDS["fetch-stock-minutes"] == ((rq.THETADATA,), True)
    for bad in (
        {**args, "symbols": []},
        {**args, "symbols": "TQQQ"},
        {**args, "symbols": ["tqqq; rm"]},
        {**args, "from": "2026-12-09", "to": "2026-12-08"},
        {**args, "from": "soon"},
        {**args, "workers": 3},
    ):
        with pytest.raises(rq.Refused):
            rq.build_argv("fetch-stock-minutes", bad, PY)
    row = {"kind": "fetch-stock-minutes", "args": json.dumps(args)}
    out = rq.result_of(row, {"complete": 2}, Path("q.log"))
    assert out["input"] == "TQQQ,SOXL 2021-01-04..2026-12-08" and out["store"] == "backtest stock_minutes.db"


def test_a_session_fetch_writes_only_a_declared_store_variant_and_is_bounded():
    args = {"store_tag": "wide", "from": "2022-05-16", "to": "2026-10-30", "workers": 4}
    argv = rq.build_argv("fetch-sessions", args, PY, "2026-11-02T18:30")
    assert argv == [PY, "-m", "cherrypick.backtest", "fetch", "--store-tag", "wide", "--cadence", "60"] + [
        "--from", "2022-05-16", "--to", "2026-10-30", "--workers", "4", "--stop-by", "2026-11-02T18:30",
    ]  # fmt: skip
    assert rq.KINDS["fetch-sessions"] == ((rq.THETADATA,), True)
    for bad, why in [
        ({**args, "store_tag": None}, "store_tag"),  # the plain store is the nightly job's
        ({**args, "store_tag": "huge"}, "store_tag"),
        ({**args, "from": "2022-13-01"}, "from"),
        ({**args, "from": "2026-11-01"}, "after"),
        ({**args, "workers": 5}, "workers"),  # past Standard's four concurrent requests
        ({**args, "cadence": "60"}, "cadence"),
        ({**args, "dataset": "TSLA"}, "dataset"),  # only a declared 0DTE dataset
        ({**args, "dataset": "qqq"}, "dataset"),
    ]:
        with pytest.raises(rq.Refused, match=why):
            rq.build_argv("fetch-sessions", bad, PY)
    row = {"kind": "fetch-sessions", "args": json.dumps(args)}
    out = rq.result_of(row, {"fetched": 3, "skipped": 1, "stopped": True}, Path("q.log"))
    assert out["input"] == "2022-05-16..2026-10-30" and out["store"] == "backtest SPX wide 0DTE store"
    assert out["report"] == {"fetched": 3, "skipped": 1, "stopped": True}


def test_a_session_fetch_of_another_dataset_names_it_and_spx_keeps_its_argv():
    args = {"store_tag": "wide", "from": "2022-05-16", "to": "2026-10-30"}
    assert "--dataset" not in rq.build_argv("fetch-sessions", {**args, "dataset": "SPX"}, PY)
    assert rq.build_argv("fetch-sessions", args, PY) == rq.build_argv(
        "fetch-sessions", {**args, "dataset": "SPX"}, PY
    )
    argv = rq.build_argv("fetch-sessions", {**args, "dataset": "NDX"}, PY)
    assert argv[argv.index("--dataset") + 1] == "NDX"
    row = {"kind": "fetch-sessions", "args": json.dumps({**args, "dataset": "QQQ"})}
    assert rq.result_of(row, {}, Path("q.log"))["store"] == "backtest QQQ wide 0DTE store"


def test_the_full_set_fetches_its_funds_into_the_full_store():
    args = {"store_tag": "full", "from": "2020-01-01", "to": "2026-11-16", "dataset": "TLT", "workers": 2}
    argv = rq.build_argv("fetch-sessions", args, PY)
    assert argv[argv.index("--store-tag") + 1] == "full" and argv[argv.index("--dataset") + 1] == "TLT"
    for sym in ("SPY", "IWM", "GLD"):
        rq.build_argv("fetch-sessions", {**args, "dataset": sym}, PY)


def test_a_listing_only_session_fetch_says_so_and_takes_only_true_or_false():
    args = {"store_tag": "full", "from": "2020-01-01", "to": "2026-11-16", "dataset": "TLT"}
    assert "--listing-only" not in rq.build_argv("fetch-sessions", args, PY)
    assert "--listing-only" not in rq.build_argv("fetch-sessions", {**args, "listing_only": False}, PY)
    assert "--listing-only" in rq.build_argv("fetch-sessions", {**args, "listing_only": True}, PY)
    with pytest.raises(rq.Refused, match="listing_only"):
        rq.build_argv("fetch-sessions", {**args, "listing_only": "yes"}, PY)
    row = {"kind": "fetch-sessions", "args": json.dumps(args)}
    report = {"symbol": "TLT", "sessions": 600, "unlisted": 1100, "listing_only": True}
    assert rq.result_of(row, report, Path("q.log"))["report"] == {"unlisted": 1100}
    assert rq.postcheck(row, report) == (None, None), "a listing pass pulls no session, so none is missed"


def test_anything_off_the_allow_list_is_refused(files):
    with pytest.raises(rq.Refused, match="unknown kind"):
        rq.build_argv("shell", {"cmd": "del /s *"}, PY)
    with pytest.raises(rq.Refused, match="not a file"):
        rq.build_argv("fetch-chains", {"requests": str(files["tmp"] / "missing.json")}, PY)
    with pytest.raises(rq.Refused, match="workers"):
        rq.build_argv("fetch-flow", {"plan": str(files["req"]), "workers": 40}, PY)


def test_a_script_must_be_committed_under_scripts_and_take_only_string_arguments(files):
    root = files["root"]
    ok = rq.build_argv(
        "script", {"path": "scripts/study.py", "args": ["--item", "17"]}, PY, root=root, tracked=_tracked
    )
    assert ok == [PY, str((root / "scripts" / "study.py").resolve()), "--item", "17"]
    with pytest.raises(rq.Refused, match="commit it first"):
        rq.build_argv("script", {"path": "scripts/draft.py"}, PY, root=root, tracked=_tracked)
    with pytest.raises(rq.Refused, match="under scripts/"):
        rq.build_argv("script", {"path": "../loose.py"}, PY, root=root, tracked=lambda r, p: True)
    # The backtest engine's studies sit in packages/backtest/scripts/; the rest of a package does not.
    bt = root / "packages" / "backtest"
    (bt / "scripts").mkdir(parents=True)
    (bt / "src").mkdir()
    (bt / "scripts" / "study.py").write_text("print('{}')\n", encoding="utf-8")
    (bt / "src" / "study.py").write_text("print(1)\n", encoding="utf-8")
    moved = rq.build_argv(
        "script", {"path": "packages/backtest/scripts/study.py"}, PY, root=root, tracked=_tracked
    )
    assert moved == [PY, str((bt / "scripts" / "study.py").resolve())]
    with pytest.raises(rq.Refused, match="packages/backtest/scripts/"):
        rq.build_argv("script", {"path": "packages/backtest/src/study.py"}, PY, root=root, tracked=_tracked)
    with pytest.raises(rq.Refused, match="list of strings"):
        rq.build_argv(
            "script", {"path": "scripts/study.py", "args": "--x; rm"}, PY, root=root, tracked=_tracked
        )


def test_a_refused_row_is_never_added(files, tmp_path):
    db = tmp_path / "q.db"
    with pytest.raises(rq.Refused):
        rq.add("item17", "shell", {}, path=db)
    assert rq.rows(db) == []
    out = rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, path=db)
    assert out["needs"] == "thetadata" and out["name"] == "item17/fetch-chains"
    (row,) = rq.rows(db)
    assert (row["study"], row["step"], row["kind"], row["status"]) == (
        "item17",
        "fetch-chains",
        "fetch-chains",
        "queued",
    )


def test_a_name_is_two_slugs_and_one_live_row_per_name(files, tmp_path):
    db = tmp_path / "q.db"
    req = {"requests": str(files["req"])}
    for bad_study in ("Item 17", "item_17", "item17/", "-item17", ""):
        with pytest.raises(rq.Refused, match="slug"):
            rq.add(bad_study, "fetch-chains", req, path=db)
    with pytest.raises(rq.Refused, match="slug"):
        rq.add("item17", "fetch-chains", req, step="Fetch Chains", path=db)
    rq.add("item17", "fetch-chains", req, path=db)
    with pytest.raises(rq.Refused, match="already queued as task 1"):
        rq.add("item17", "fetch-chains", req, path=db)
    rq.add("item17", "fetch-chains", req, step="fetch-chains-2016", path=db)  # another step is another row
    assert rq.cancel(1, db)["ok"]
    rq.add("item17", "fetch-chains", req, path=db)  # a cancelled row is not live: the name is free again
    assert [r["study"] for r in rq.rows(db, study="item17")] == ["item17"] * 3
    assert rq.rows(db, study="flow-tags") == []


# --- when a task may start ----------------------------------------------------------------------


def _row(**over):
    r = {"id": 1, "kind": "fetch-chains", "needs": "thetadata", "not_before": None, "stop_by": None}
    r.update(over)
    return r


def test_a_thetadata_task_waits_for_the_lock_and_the_backtest_fetch_window():
    assert rq.ready(_row(), _at("2026-10-26T14:00"), _weekday, False) is None
    assert "held by another" in rq.ready(_row(), _at("2026-10-26T14:00"), _weekday, True)
    assert "backtest-fetch window" in rq.ready(_row(), _at("2026-10-26T19:00"), _weekday, False)
    # Not a trading day: no nightly fetch, so no blackout.
    assert rq.ready(_row(), _at("2026-10-25T19:00"), _weekday, False) is None
    # A script needs no session: neither holds it back.
    assert rq.ready(_row(kind="script", needs=""), _at("2026-10-26T19:00"), _weekday, True) is None


def test_not_before_holds_a_row_and_a_passed_stop_by_never_starts_it():
    assert "held until" in rq.ready(
        _row(not_before="2026-10-27T09:00"), _at("2026-10-26T14:00"), _weekday, False
    )
    assert "stop-by has passed" in rq.ready(
        _row(stop_by="2026-10-26T12:00"), _at("2026-10-26T14:00"), _weekday, False
    )


def test_the_blackout_follows_the_nightly_fetch_time():
    assert rq.blackout({}) == rq.BLACKOUT == ("18:30", "20:30")
    assert rq.blackout({"backtest": {"fetch_at": "19:30"}}) == ("19:15", "21:15")
    moved = rq.blackout({"backtest": {"fetch_at": "19:30"}})
    assert rq.ready(_row(), _at("2026-10-26T18:45"), _weekday, False, moved) is None
    assert "window" in rq.ready(_row(), _at("2026-10-26T19:20"), _weekday, False, moved)


def test_the_stop_by_is_the_next_blackout_or_the_rows_own_if_sooner():
    # Saturday evening: the next blackout is Monday's.
    assert rq.stop_by_for(_row(), _at("2026-10-24T20:00"), _weekday) == "2026-10-26T18:30"
    assert rq.stop_by_for(_row(), _at("2026-10-26T10:00"), _weekday) == "2026-10-26T18:30"
    # After Monday's window: Tuesday's.
    assert rq.stop_by_for(_row(), _at("2026-10-26T21:00"), _weekday) == "2026-10-27T18:30"
    assert (
        rq.stop_by_for(_row(stop_by="2026-10-26T12:00"), _at("2026-10-26T10:00"), _weekday)
        == "2026-10-26T12:00"
    )
    assert rq.stop_by_for(_row(kind="script", needs=""), _at("2026-10-26T10:00"), _weekday) is None


# --- what a run leaves behind -------------------------------------------------------------------


def test_a_stopped_fetch_resumes_unless_its_own_stop_by_stopped_it():
    assert rq.outcome(_row(), 0, {"stopped": True}, _at("2026-10-26T18:30")) == "queued"
    assert (
        rq.outcome(_row(stop_by="2026-10-26T12:00"), 0, {"stopped": True}, _at("2026-10-26T12:00"))
        == "stopped"
    )
    assert rq.outcome(_row(), 0, {"stopped": False}, _at("2026-10-26T12:00")) == "done"
    assert rq.outcome(_row(), 1, {}, _at("2026-10-26T12:00")) == "failed"


def test_the_report_is_the_last_json_the_verb_printed():
    out = 'chains 500/900 (2.9/s)\n{\n "complete": 3,\n "nested": {\n  "a": 1\n },\n "stopped": true\n}\n'
    assert rq.last_json(out) == {"complete": 3, "nested": {"a": 1}, "stopped": True}
    assert rq.last_json("no report") == {}


class _Proc:
    def __init__(self, code: int, out: str):
        self.pid = 4242
        self.returncode = code
        self._out = out

    def communicate(self, timeout=None):
        return self._out, None


def _run(db, now, code=0, out='{\n "complete": 2,\n "stopped": false\n}\n', monkeypatch=None):
    sent = []
    spawned = []

    def spawn(argv, **kw):
        spawned.append(argv)
        return _Proc(code, out)

    result = rq.run_next(
        path=db,
        now=lambda: _at(now),
        is_trading_day=_weekday,
        spawn=spawn,
        notify=lambda level, title, msg: sent.append((level, title)),
    )
    return result, spawned, sent


def test_one_run_takes_the_oldest_ready_row_and_notifies(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="second", path=db)
    result, spawned, sent = _run(db, "2026-10-24T20:00")
    assert result["ran"] == 1 and result["status"] == "done"
    assert spawned[0][-2:] == ["--stop-by", "2026-10-26T18:30"]
    assert sent == [("INFO", "Research task done: item17/first")]
    statuses = {r["step"]: r["status"] for r in rq.rows(db)}
    assert statuses == {"first": "done", "second": "queued"}


def test_a_nightly_refresh_row_finishes_quietly_with_or_without_gaps(files, tmp_path, monkeypatch):
    """The full set's nightly refresh (`fullsetrefresh`) is logged, never announced (the user's call,
    2026-12-05): no notice for a done row, nor for one done with gaps. Another study's still speaks."""
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    rq.add("fullset-refresh", "fetch-chains", {"requests": str(files["req"])}, step="clean", path=db)
    rq.add("fullset-refresh", "fetch-chains", {"requests": str(files["req"])}, step="gaps", path=db)
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="by-hand", path=db)
    result, _, sent = _run(db, "2026-10-24T20:00")
    assert result["status"] == "done" and sent == []
    result, _, sent = _run(db, "2026-10-24T20:00", out='{"complete": 1, "empty": 9}')
    assert result["status"] == "done" and sent == []
    result, _, sent = _run(db, "2026-10-24T20:00", out='{"complete": 1, "empty": 9}')
    assert sent == [("WARNING", "Research task done with gaps: fullset/by-hand")]


def test_each_task_is_opted_out_of_power_throttling_at_its_spawn(files, tmp_path, monkeypatch):
    """2026-11-05: the opt-out is not inherited, and the queue left its tasks to Windows, so every
    study ran throttled under the service. Each spawned task is handed to `never_throttle_child`."""
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    seen = []
    monkeypatch.setattr(rq._procs, "never_throttle_child", lambda proc: seen.append(proc.pid) or True)
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)
    result, spawned, _ = _run(db, "2026-10-24T20:00")
    assert result["ran"] == 1 and len(spawned) == 1
    assert seen == [4242]


def test_each_task_runs_below_normal_priority(files, tmp_path, monkeypatch):
    """Unthrottled research must take only the CPU the live and paper loops leave: each task is
    started below normal priority, which its replays inherit."""
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq._procs, "BELOW_NORMAL_PRIORITY_CLASS", 0x4000)
    flags = []

    def spawn(argv, **kw):
        flags.append(kw.get("creationflags", 0))
        return _Proc(0, '{"complete": 1}')

    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)
    rq.run_next(path=db, now=lambda: _at("2026-10-24T20:00"), is_trading_day=_weekday, spawn=spawn,
                notify=lambda *a: None)  # fmt: skip
    assert len(flags) == 1 and flags[0] & 0x4000


def test_the_job_runs_ready_rows_back_to_back_reading_config_before_each(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="second", path=db)
    loads = []

    def load():
        loads.append(1)
        return {}

    def run(cfg):
        return rq.run_next(
            cfg,
            path=db,
            now=lambda: _at("2026-10-24T20:00"),
            is_trading_day=_weekday,
            spawn=lambda argv, **kw: _Proc(0, '{"complete": 1}'),
            notify=lambda *a: None,
        )

    out = rq.run_ready(load, run=run)
    assert out["ok"] and out["ran"] == [1, 2] and out["last"]["ran"] is None
    assert len(loads) == 3  # each row, then the pass that found none ready
    assert {r["status"] for r in rq.rows(db)} == {"done"}


def test_the_chain_stops_after_a_row_put_back_and_carries_on_past_a_failure():
    replies = iter(
        [
            {"ok": False, "ran": 1, "status": "failed"},
            {"ok": True, "ran": 2, "status": "queued"},  # a fetch stopped for the blackout
            {"ok": True, "ran": 2, "status": "done"},  # never reached: no retry in a loop
        ]
    )
    out = rq.run_ready(dict, run=lambda cfg: next(replies))
    assert out["ran"] == [1, 2] and out["ok"] is False
    assert next(replies)["status"] == "done"


def test_a_finished_fetch_points_to_its_counts_its_input_and_its_log(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, path=db)
    _run(db, "2026-10-24T20:00", out='{\n "complete": 2,\n "refused": 1,\n "stopped": false\n}\n')
    result = json.loads(rq.rows(db)[0]["result"])
    assert result["report"] == {"complete": 2, "refused": 1, "stopped": False}
    assert result["input"] == str(files["req"]) and "eod_chains.db" in result["store"]
    assert result["log"].endswith("1.log")


def test_a_script_must_write_its_declared_output_to_be_done(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    db = tmp_path / "q.db"
    report = tmp_path / "out" / "item17-report.md"
    script = {"path": "scripts/study.py"}
    rq.add(
        "item17",
        "script",
        script,
        step="study",
        output=str(report),
        path=db,
        root=files["root"],
        tracked=_tracked,
    )
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    _, _, sent = _run(db, "2026-10-26T10:00", out="")
    row = rq.rows(db)[0]
    assert row["status"] == "failed" and "was not written" in row["note"]
    assert sent == []  # the watchdog's standing list says it (`attention`), not the runner
    # Written this time: done, and the row points at it.
    report.parent.mkdir()
    report.write_text("verdict", encoding="utf-8")
    rq.add(
        "item17",
        "script",
        script,
        step="study",
        output=str(report),
        path=db,
        root=files["root"],
        tracked=_tracked,
    )
    _, _, sent = _run(db, "2026-10-26T10:00", out="")
    row = rq.rows(db)[0]
    assert row["status"] == "done"
    assert json.loads(row["result"])["output"] == str(report) and json.loads(row["result"])["output_exists"]
    assert sent[0][1] == "Research task done: item17/study"
    # The output is stamped with the version of the script that wrote it (a script with no log: 0).
    assert json.loads(row["result"])["version"] == 0
    assert (
        json.loads(report.with_name(f"{report.stem}.version.json").read_text(encoding="utf-8"))["version"]
        == 0
    )


def test_a_failure_is_recorded_and_a_stopped_fetch_goes_back_to_the_queue(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="bad", path=db)
    _, _, sent = _run(db, "2026-10-26T10:00", code=1, out="")
    assert sent == [] and rq.rows(db)[0]["status"] == "failed"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="long", path=db)
    _, _, sent = _run(db, "2026-10-26T10:00", out='{\n "stopped": true\n}\n')
    assert sent == []  # stopped for the window: no news, it resumes
    long_row = next(r for r in rq.rows(db) if r["step"] == "long")
    assert long_row["status"] == "queued" and long_row["runs"] == 1 and "resumes" in long_row["note"]


def test_nothing_starts_in_the_window_and_an_orphaned_running_row_is_queued_again(
    files, tmp_path, monkeypatch
):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "pid_alive", lambda pid: False)
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, path=db)
    result, spawned, _ = _run(db, "2026-10-26T19:00")
    assert result["ran"] is None and spawned == [] and "window" in result["waiting"][1]
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET status = 'running', pid = 99999 WHERE id = 1")
    result, spawned, _ = _run(db, "2026-10-26T21:00")
    assert result["recovered"] == [1]
    assert spawned and rq.rows(db)[0]["status"] == "done"


def test_only_a_queued_row_is_cancelled(files, tmp_path):
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, path=db)
    assert rq.cancel(1, db)["status"] == "cancelled"
    assert rq.cancel(1, db)["ok"] is False
    assert rq.cancel(7, db)["ok"] is False


def _script_row(files, db, output, stores):
    return rq.add(
        "item19",
        "script",
        {"path": "scripts/study.py"},
        step="fetch",
        output=output,
        path=db,
        root=files["root"],
        tracked=_tracked,
        stores=lambda: stores,
    )


def test_an_output_naming_a_vendor_store_must_be_that_store(files, tmp_path):
    vendor = tmp_path / "data" / "backtest" / "vendor" / "thetadata"
    stores = {"ok": True, "dir": str(vendor), "files": ["SPX-60s.db", "SPX-time-warp.db"]}
    db = tmp_path / "q.db"
    # item 19, 2026-10-26: the store's name one directory up, so a complete fetch read as failed.
    with pytest.raises(rq.Refused, match="lives at"):
        _script_row(files, db, str(vendor.parent / "SPX-time-warp.db"), stores)
    assert rq.rows(db) == []
    assert _script_row(files, db, str(vendor / "SPX-time-warp.db"), stores)["status"] == "queued"


def test_an_output_that_is_no_store_or_unknown_stores_is_not_judged(files, tmp_path):
    vendor = tmp_path / "vendor" / "thetadata"
    stores = {"ok": True, "dir": str(vendor), "files": ["SPX-60s.db"]}
    db = tmp_path / "q.db"
    assert _script_row(files, db, str(tmp_path / "results" / "verdict.json"), stores)["status"] == "queued"
    rq.cancel(1, db)
    # The backtest could not say where its stores live: the check cannot fire, and says so in its doc.
    assert _script_row(files, db, str(tmp_path / "SPX-60s.db"), None)["status"] == "queued"


# --- a row that did nothing, and what a failure says ---------------------------------------------


def _ran(db, out, code=0, now="2026-10-24T20:00"):
    """One run with the whole notification kept: (level, title, message)."""
    sent = []
    rq.run_next(
        path=db,
        now=lambda: _at(now),
        is_trading_day=_weekday,
        spawn=lambda argv, **kw: _Proc(code, out),
        notify=lambda level, title, msg: sent.append((level, title, msg)),
    )
    return rq.rows(db)[0], sent


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    return tmp_path / "q.db"


def _sessions(db, dataset=None):
    args = {"store_tag": "wide", "from": "2024-01-02", "to": "2024-01-31"}
    if dataset:
        args["dataset"] = dataset
    rq.add("item68", "fetch-sessions", args, step="fetch", path=db)


def test_a_session_fetch_that_fetched_another_symbol_fails(queue):
    # Item 68, 2026-11-12: a runner that dropped `dataset` fetched SPX for a QQQ row, skipped every
    # session as already held and exited 0.
    _sessions(queue, "QQQ")
    row, sent = _ran(queue, '{"symbol": "SPX", "sessions": 21, "fetched": 0, "refused": 0, "skipped": 21}')
    assert row["status"] == "failed" and "SPX" in row["note"] and "QQQ" in row["note"]
    assert sent == []


def _ran_twice(db, out):
    """A fetch's first pass and the one repeat it is given by itself (`repeat_pass`), ten minutes on."""
    first, _ = _ran(db, out)
    assert first["status"] == "queued" and "queued once more to ask again" in first["note"]
    return _ran(db, out, now="2026-10-24T20:10")


def test_a_fetch_that_fetched_nothing_it_was_asked_for_fails(queue, files):
    rq.add("item54", "fetch-chains", {"requests": str(files["req"])}, path=queue)
    row, _ = _ran_twice(
        queue, '{"asked": 40, "already": 0, "todo": 40, "complete": 0, "empty": 12, "refused": 28}'
    )
    assert row["status"] == "failed" and "nothing fetched" in row["note"]
    rq.add("item68", "fetch-sessions", {"store_tag": "wide", "from": "2024-01-02", "to": "2024-01-31",
           "dataset": "NDX"}, step="all-refused", path=queue)  # fmt: skip
    row, _ = _ran_twice(queue, '{"symbol": "NDX", "sessions": 21, "fetched": 0, "refused": 21, "skipped": 0}')
    assert row["status"] == "failed" and "nothing fetched" in row["note"]


def test_a_fetch_with_nothing_left_to_do_or_mostly_fetched_is_done(queue, files):
    # A resumed fetch whose requests were all already held did nothing, rightly.
    rq.add("item54", "fetch-chains", {"requests": str(files["req"])}, path=queue)
    row, sent = _ran(
        queue, '{"asked": 40, "already": 40, "todo": 0, "complete": 0, "empty": 0, "refused": 0}'
    )
    assert row["status"] == "done" and row["note"] is None and sent[0][0] == "INFO"
    _sessions(queue, "QQQ")
    row, sent = _ran(queue, '{"symbol": "QQQ", "sessions": 21, "fetched": 20, "refused": 1, "skipped": 0}')
    assert row["status"] == "done" and row["note"] is None and sent[0][0] == "INFO"


def test_a_repeat_pass_refused_only_as_before_is_done_and_said_so(queue, files):
    # Item 57's forward fetch-2 (row 346): two paths the vendor drops every time, refused again the
    # same way; nothing was left it would serve, so the pass is done, with a warning.
    rq.add("item57", "fetch-chain-paths", {"requests": str(files["req"])}, path=queue)
    report = (
        '{"asked": 1688, "already": 1686, "todo": 2, "complete": 0, "empty": 0, "refused": 2, "settled": 2}'
    )
    row, sent = _ran(queue, report)
    assert row["status"] == "done" and "nothing left the vendor will serve" in row["note"]
    assert sent[0][0] == "WARNING"


@pytest.mark.parametrize(
    "counts",
    ['"empty": 0, "refused": 2, "settled": 1', '"empty": 1, "refused": 1, "settled": 1'],
    ids=["a-refusal-that-could-pass", "an-empty"],
)
def test_a_repeat_pass_with_anything_but_settled_refusals_still_fails(queue, files, counts):
    rq.add("item57", "fetch-chain-paths", {"requests": str(files["req"])}, path=queue)
    row, _ = _ran_twice(queue, '{"asked": 4, "already": 2, "todo": 2, "complete": 0, ' + counts + "}")
    assert row["status"] == "failed" and "nothing fetched" in row["note"]


def test_a_fetch_mostly_refused_is_done_but_said_out_loud(queue):
    # Item 68's NDX store: most sessions refused no_data, some fetched. Partial data is data; the share
    # goes on the row and the notification is a warning.
    _sessions(queue, "NDX")
    row, sent = _ran(queue, '{"symbol": "NDX", "sessions": 20, "fetched": 4, "refused": 16, "skipped": 0}')
    assert row["status"] == "done" and "16 of 20" in row["note"]
    assert sent[0][0] == "WARNING" and "16 of 20" in sent[0][2]


def test_a_script_that_printed_a_refusal_fails_even_on_exit_0(queue, files, monkeypatch):
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    rq.add("item52", "script", {"path": "scripts/study.py"}, step="study", path=queue,
           root=files["root"], tracked=_tracked)  # fmt: skip
    row, _ = _ran(queue, '{"refused": "requests not fetched", "missing_chain_requests": 116}')
    assert row["status"] == "failed" and "requests not fetched" in row["note"]


def test_a_verdict_block_with_an_arm_judged_on_no_trades_fails(queue, files, monkeypatch, tmp_path):
    # Items 47 and 54 ran on zero trades (a C/P key against a CALL/PUT store) and exited 0.
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    monkeypatch.setattr(rq, "stamp_output", lambda row: 0)
    out = tmp_path / "out" / "results.json"
    out.parent.mkdir()
    out.write_text(json.dumps({"rule": {}, "arms": {"A": {"n": 40}, "B": {"n": 0}}}), encoding="utf-8")
    rq.add("item54", "script", {"path": "scripts/study.py"}, step="study", output=str(out), path=queue,
           root=files["root"], tracked=_tracked)  # fmt: skip
    row, _ = _ran(queue, "{}")
    assert row["status"] == "failed" and "arm(s) B" in row["note"]
    # Every arm judged something: done. A file that is not a verdict block is left alone.
    out.write_text(json.dumps({"rule": {}, "arms": {"A": {"n": 40}}}), encoding="utf-8")
    rq.add("item54", "script", {"path": "scripts/study.py"}, step="study", output=str(out), path=queue,
           root=files["root"], tracked=_tracked)  # fmt: skip
    assert _ran(queue, "{}")[0]["status"] == "done"
    assert rq.zero_trade_arms({"arms": {"A": {"n": 0}}}) == [] and rq.zero_trade_arms(None) == []


def test_a_smoke_excuses_only_the_warmup_arms_it_names_and_says_so(queue, files, monkeypatch, tmp_path):
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    monkeypatch.setattr(rq, "stamp_output", lambda row: 0)
    out = tmp_path / "out" / "smoke.json"
    out.parent.mkdir()

    def run(doc):
        out.write_text(json.dumps(doc), encoding="utf-8")
        rq.add("item104", "script", {"path": "scripts/study.py"}, step="smoke", output=str(out), path=queue,
               root=files["root"], tracked=_tracked)  # fmt: skip
        return _ran(queue, "{}")[0]

    why = "its gate reads a year of skew"
    empty = {"A": {"n": 0}, "B": {"n": 0}}
    gated = {"rule": {}, "arms": empty, "smoke": True, "warmup_arms": {"A": why, "B": why}}
    row = run(gated)
    assert row["status"] == "done" and "warm-up arm(s) A, B (its gate reads a year of skew)" in row["note"]
    # an arm it does not name still fails a smoke where no arm traded
    row = run({**gated, "warmup_arms": {"A": why}})
    assert row["status"] == "failed" and "arm(s) B" in row["note"]
    # a full study's empty arm is never excused, nor an arm named without a reason
    row = run({**gated, "smoke": False})
    assert row["status"] == "failed" and "arm(s) A, B" in row["note"]
    row = run({**gated, "warmup_arms": {"A": "", "B": " "}})
    assert row["status"] == "failed" and "arm(s) A, B" in row["note"]


def test_a_smoke_where_an_arm_traded_passes_empty_arms_with_a_warning(queue, files, monkeypatch, tmp_path):
    # Items 157 and 160 (#2136): a VIX-band or rare-signal arm cannot trade in a smoke's short sample
    # while the other arms do. The smoke passes and names them; the full study still judges them.
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    monkeypatch.setattr(rq, "stamp_output", lambda row: 0)
    out = tmp_path / "out" / "smoke.json"
    out.parent.mkdir()

    def run(doc, step="smoke"):
        out.write_text(json.dumps(doc), encoding="utf-8")
        rq.add("item104", "script", {"path": "scripts/study.py"}, step=step, output=str(out), path=queue,
               root=files["root"], tracked=_tracked)  # fmt: skip
        return _ran(queue, "{}")[0]

    arms = {"all": {"n": 18}, "vix-high": {"n": 0}, "vix-crisis": {"n": 0}, "gated": {"n": 0}}
    doc = {"rule": {}, "arms": arms, "smoke": True, "warmup_arms": {"gated": "reads a year of skew"}}
    row = run(doc)
    assert row["status"] == "done"
    assert "no trades in vix-crisis, vix-high on the sample" in row["note"]
    assert "gated (reads a year of skew)" in row["note"]
    # no arm traded: the smoke fails on the arms nobody explained
    row = run({**doc, "arms": {a: {"n": 0} for a in arms}})
    assert row["status"] == "failed" and "arm(s) all, vix-crisis, vix-high" in row["note"]
    # the full study is never excused
    row = run({**doc, "smoke": False}, step="study")
    assert row["status"] == "failed" and "arm(s) gated, vix-crisis, vix-high" in row["note"]


def test_a_failure_says_the_last_thing_the_task_wrote(queue, files, tmp_path):
    rq.add("item74", "fetch-chains", {"requests": str(files["req"])}, step="study", path=queue)
    log = tmp_path / "logs" / "1.log"

    def spawn(argv, stderr=None, **kw):
        stderr.write("Traceback (most recent call last):\n  File x\nTypeError: '<' not supported\n\n")
        return _Proc(1, "")

    sent = []
    rq.run_next(path=queue, now=lambda: _at("2026-10-24T20:00"), is_trading_day=_weekday, spawn=spawn,
                notify=lambda level, title, msg: sent.append((level, title, msg)))  # fmt: skip
    row = rq.rows(queue)[0]
    assert row["status"] == "failed" and "TypeError: '<' not supported" in row["note"]
    # The note is where the standing list reads why from; the runner sends no notice of its own.
    assert sent == [] and json.loads(row["result"])["log"] == str(log)


# --- the job restarts itself on new code ---------------------------------------------------------


def test_the_job_stops_between_rows_once_its_code_has_changed():
    replies = iter([{"ok": True, "ran": 1, "status": "done"}, {"ok": True, "ran": 2, "status": "done"}])
    changed = iter([False, True])
    out = rq.run_ready(dict, run=lambda cfg: next(replies), code_changed=lambda: next(changed))
    # Row 1 ran on the code the job started with; row 2 is left for a fresh process.
    assert out["ran"] == [1] and out["ok"] and "code" in out["restart"]
    assert next(replies)["ran"] == 2


def test_the_code_watch_sees_a_change_to_a_loaded_source_file(tmp_path):
    src = tmp_path / "mod.py"
    src.write_text("x = 1\n", encoding="utf-8")
    changed = rq.watch_code([src])
    assert changed() is False
    src.write_text("x = 2\n", encoding="utf-8")
    assert changed() is True


def test_queue_order_is_the_runners_ready_first_then_waiting_by_priority():
    """The order `queue-list` reports: a raised row queued last still comes first, and a study whose
    inputs are in comes before any priority, as `run_order` has it."""
    rows = [
        {"id": 378, "kind": "script", "after": None, "priority": 0, "waits": "ready"},
        {"id": 384, "kind": "script", "after": None, "priority": 0, "waits": "ready"},
        {"id": 390, "kind": "fetch-intraday-chains", "after": None, "priority": 10, "waits": "ready"},
        {
            "id": 391,
            "kind": "fetch-sessions",
            "after": "fullset/probe",
            "priority": 10,
            "waits": "waits for fullset/probe",
        },
        {
            "id": 379,
            "kind": "fetch-chain-paths",
            "after": "item91/plan",
            "priority": 0,
            "waits": "waits for item91/plan",
        },
        {"id": 400, "kind": "script", "after": "x/fetch", "priority": 0, "waits": "ready"},
    ]
    assert [r["id"] for r in rq.queue_order(rows)] == [400, 390, 378, 384, 391, 379]


def _lane_db(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    db = tmp_path / "q.db"
    rq.add("item90", "script", {"path": "scripts/study.py"}, step="study", path=db,
           root=files["root"], tracked=_tracked)  # fmt: skip
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="probe", priority=10, path=db)
    rq.add("item91", "script", {"path": "scripts/study.py"}, step="plan", path=db,
           root=files["root"], tracked=_tracked)  # fmt: skip
    return db


def _lane_run(db, lane, cfg=None, on_spawn=None):
    spawned = []

    def spawn(argv, **kw):
        spawned.append(argv)
        if on_spawn is not None:
            on_spawn()
        return _Proc(0, '{"complete": 1}')

    out = rq.run_next(cfg, path=db, now=lambda: _at("2026-10-24T20:00"), is_trading_day=_weekday, spawn=spawn,
                      notify=lambda *a: None, licence=lambda: None, lane=lane)  # fmt: skip
    return out, spawned


ONE_SLOT = {"research_queue": {"local_slots": 1}}


def test_a_study_running_in_the_local_lane_does_not_hold_up_a_fetch(files, tmp_path, monkeypatch):
    db = _lane_db(files, tmp_path, monkeypatch)
    with rq.connect(db) as conn:  # item 90's study is running, as it was on 11-18
        conn.execute("UPDATE tasks SET status = 'running', pid = 4242 WHERE id = 1")
    monkeypatch.setattr(rq, "pid_alive", lambda pid: True)
    out, spawned = _lane_run(db, "vendor")
    assert out["ran"] == 2 and "fetch-chains" in spawned[0]
    # With one local slot the lane is busy with the study: its plan waits; without a lane, nothing
    # starts at all.
    out, spawned = _lane_run(db, "local", ONE_SLOT)
    assert out["ran"] is None and out["why"] == "a task is running in the local lane" and spawned == []
    out, _ = _lane_run(db, None)
    assert out["ran"] is None and out["why"] == "a task is running"


def test_a_second_local_slot_starts_a_row_beside_the_running_one(files, tmp_path, monkeypatch):
    db = _lane_db(files, tmp_path, monkeypatch)
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET status = 'running', pid = 4242 WHERE id = 1")
    monkeypatch.setattr(rq, "pid_alive", lambda pid: True)
    assert rq.slots(None, "local") == 2 and rq.slots(None, "vendor") == 1 and rq.slots(None, None) == 1
    out, spawned = _lane_run(db, "local")
    assert out["ran"] == 3 and spawned[0][-1].endswith("study.py")
    # Both slots are taken now (row 3 is done in the stub, so mark it running again): nothing more starts.
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET status = 'running', pid = 4343 WHERE id = 3")
    out, spawned = _lane_run(db, "local")
    assert out["ran"] is None and out["why"] == "2 tasks are running in the local lane" and spawned == []


def test_the_pick_holds_the_queue_locked_until_its_row_is_running(files, tmp_path, monkeypatch):
    """Two local jobs tick together: while one picks and starts a row, the other cannot take the lock
    it needs to pick, so they never start the same row."""
    import sqlite3

    db = _lane_db(files, tmp_path, monkeypatch)
    seen = []

    def other_job():
        other = sqlite3.connect(db, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            seen.append("took the lock")
        except sqlite3.OperationalError as exc:
            seen.append(str(exc))
        finally:
            other.close()

    out, _ = _lane_run(db, "local", on_spawn=other_job)
    assert out["ran"] == 1 and seen == ["database is locked"]


def test_recover_leaves_a_row_another_job_restarted_since_it_read(files, tmp_path, monkeypatch):
    """Two local jobs tick after a restart and both see row 1 orphaned: one re-queues and starts it,
    and the other's stale re-queue must not undo that (it would start the row a second time)."""
    db = _lane_db(files, tmp_path, monkeypatch)
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET status = 'running', pid = 111 WHERE id = 1")

    def dead_and_restarted_meanwhile(pid):
        with rq.connect(db) as other:  # the other job: re-queued it, picked it, started it as pid 222
            other.execute("UPDATE tasks SET pid = 222 WHERE id = 1")
        return False

    monkeypatch.setattr(rq, "pid_alive", dead_and_restarted_meanwhile)
    conn = rq.connect(db)
    with conn:
        assert rq.recover(conn) == []
    conn.close()
    row = next(r for r in rq.rows(db) if r["id"] == 1)
    assert row["status"] == "running" and row["pid"] == 222


def test_a_job_that_cannot_take_the_lock_waits_for_the_next_tick(files, tmp_path, monkeypatch):
    import sqlite3

    db = _lane_db(files, tmp_path, monkeypatch)
    holder = sqlite3.connect(db)
    holder.execute("BEGIN IMMEDIATE")  # the other slot's job, mid-pick
    try:
        monkeypatch.setattr(
            rq.sqlite3, "connect", lambda *a, **k: sqlite3.Connection(*a, **{**k, "timeout": 0})
        )
        out, spawned = _lane_run(db, "local")
    finally:
        holder.rollback()
        holder.close()
    assert out["ran"] is None and "the queue is busy" in out["why"] and spawned == []


def test_one_output_spelt_two_ways_is_still_one_output(tmp_path):
    p = tmp_path / "out.json"
    running = [{"id": 1, "study": "a", "step": "study", "output": str(p)}]
    assert (
        rq.output_wait({"id": 2, "output": str(tmp_path / "x" / ".." / "out.json")}, running)
        == "waits for a/study, which writes the same output"
    )
    assert rq.output_wait({"id": 2, "output": str(tmp_path / "other.json")}, running) is None
    # Case names one file only where the filesystem folds it (Windows, the supervisor's host).
    upper = rq.output_wait({"id": 2, "output": str(p).upper()}, running)
    assert (upper is not None) == (os.name == "nt")


def test_two_rows_that_write_one_output_never_run_at_once(files, tmp_path, monkeypatch):
    db = _lane_db(files, tmp_path, monkeypatch)
    with rq.connect(db) as conn:
        conn.execute("UPDATE tasks SET output = 'research/out.json' WHERE id IN (1, 3)")
        conn.execute("UPDATE tasks SET status = 'running', pid = 4242 WHERE id = 1")
    monkeypatch.setattr(rq, "pid_alive", lambda pid: True)
    out, spawned = _lane_run(db, "local")
    assert out["ran"] is None and spawned == []
    assert out["waiting"][3] == "waits for item90/study, which writes the same output"
    running = [r for r in rq.rows(db) if r["status"] == "running"]
    assert rq.output_wait({"id": 9, "output": "research/other.json"}, running) is None


def test_each_lane_takes_only_its_own_rows(files, tmp_path, monkeypatch):
    db = _lane_db(files, tmp_path, monkeypatch)
    out, spawned = _lane_run(db, "local")
    assert out["ran"] == 1 and spawned[0][-1].endswith("study.py")  # the oldest script, not the raised fetch
    out, _ = _lane_run(db, "vendor")
    assert out["ran"] == 2
    assert [rq.lane_of(r) for r in rq.rows(db)] == ["local", "vendor", "local"]
    with pytest.raises(ValueError, match="lane is one of"):
        rq.run_next(path=db, lane="both")


def test_positions_count_within_each_lane():
    rows = [
        {"id": 378, "kind": "script", "after": None, "priority": 0, "waits": "ready"},
        {"id": 390, "kind": "fetch-intraday-chains", "after": None, "priority": 10, "waits": "ready"},
        {"id": 384, "kind": "script", "after": None, "priority": 0, "waits": "ready"},
        {"id": 391, "kind": "fetch-sessions", "after": "fullset/probe", "priority": 10, "waits": "waits"},
    ]
    assert rq.positions(rows) == {390: 1, 391: 2, 378: 1, 384: 2}


def test_a_finished_study_names_its_verdict_and_how_to_record_it():
    assert rq.verdict_words({"verdict": {"orb-put-spread": "fail", "adx-condor": "fail"}}) == (
        "orb-put-spread fail, adx-condor fail"
    )
    assert rq.verdict_words({"verdict": "fail"}) is None
    assert rq.verdict_words({"verdict": {"a": 1.5}}) is None  # a figure is never named
    assert rq.verdict_words(None) is None


def test_the_finish_notice_carries_the_verdict(files, tmp_path, monkeypatch):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    out = tmp_path / "results.json"
    out.write_text(json.dumps({"verdict": {"arm-a": "fail"}}), encoding="utf-8")
    db = tmp_path / "q.db"
    rq.add("item90", "script", {"path": "scripts/study.py"}, step="study", output=str(out), path=db,
           root=files["root"], tracked=_tracked)  # fmt: skip
    sent = []
    rq.run_next(path=db, now=lambda: _at("2026-10-24T20:00"), is_trading_day=_weekday,
                spawn=lambda argv, **kw: _Proc(0, "{}"), licence=lambda: None,
                notify=lambda level, title, msg: sent.append(msg))  # fmt: skip
    assert "verdict: arm-a fail;" in sent[-1]


KIT = {
    "rule": {"t_bar": 2.0, "min_n": 30},
    "arms": {
        "arm-a": {"n": 40, "parts": {}, "verdict": "fail"},
        "arm-b": {"n": 40, "parts": {}, "verdict": "pass"},
    },
    "verdict": {"arm-a": "fail", "arm-b": "pass"},
}


def _register(register_rows, results=None, status="declared"):
    register_rows(
        [{"id": 90, "study": "item90", "status": status, "outcome": None, "results": results or []}]
    )


def _register_row():
    from cherrypick.orchestrator import hypotheses

    return hypotheses.load()["hypotheses"][0]


def _finish(files, tmp_path, monkeypatch, step, out, doc=KIT):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(rq, "repo_root", lambda: files["root"])
    monkeypatch.setattr(rq, "git_tracked", _tracked)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc), encoding="utf-8")
    db = tmp_path / "q.db"
    rq.add("item90", "script", {"path": "scripts/study.py"}, step=step, output=str(out), path=db,
           root=files["root"], tracked=_tracked)  # fmt: skip
    sent = []
    rq.run_next(path=db, now=lambda: _at("2026-10-24T20:00"), is_trading_day=_weekday,
                spawn=lambda argv, **kw: _Proc(0, "{}"), licence=lambda: None,
                notify=lambda level, title, msg: sent.append(msg))  # fmt: skip
    return sent[-1]


def test_a_finished_study_is_recorded_in_the_register_once(files, tmp_path, monkeypatch, register_rows):
    from cherrypick.core import home as core_home

    from cherrypick.orchestrator import hypotheses

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    _register(register_rows)
    out = tmp_path / "data" / "item90" / "results.json"
    said = _finish(files, tmp_path, monkeypatch, "study", out)
    assert "verdict: arm-a fail, arm-b pass; recorded on this machine as passed" in said
    row = _register_row()
    assert row["status"] == "passed" and row["results"] == ["{home}/data/item90/results.json"]
    assert row["outcome"] == "pass: arm-a fail; arm-b pass, by the declared rule"
    assert row["recorded_by"].startswith("queue task")
    # Its Result paragraph is drafted from the kit's block, beside the register.
    md = hypotheses.results_path("item90").read_text(encoding="utf-8")
    assert md.startswith("- **Result (") and "pass, `arm-b`" in md
    # A re-run never rewrites a recorded verdict.
    again = _finish(
        files, tmp_path, monkeypatch, "study", out, {**KIT, "verdict": {"arm-a": "fail", "arm-b": "fail"}}
    )
    assert "the register already records item90 (passed): not recorded" in again
    assert _register_row()["status"] == "passed"


def test_only_the_studys_result_is_recorded(files, tmp_path, monkeypatch, register_rows):
    from cherrypick.core import home as core_home

    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    # A smoke run writes a verdict block too, and is not the result.
    _register(register_rows)
    said = _finish(files, tmp_path, monkeypatch, "smoke", tmp_path / "data" / "item90" / "smoke.json")
    assert "not a register study's result: not recorded" in said
    # Where the row names its result, only that file records.
    _register(register_rows, results=["{home}/data/item90/results.json"])
    said = _finish(files, tmp_path, monkeypatch, "study", tmp_path / "data" / "item90" / "other.json")
    assert "is not the result item90's row names: not recorded" in said
    # A result without the study kit's block stays a hand record.
    said = _finish(
        files,
        tmp_path,
        monkeypatch,
        "study",
        tmp_path / "data" / "item90" / "results.json",
        {"verdict": {"a": "fail"}},
    )
    assert "not recorded: the result carries no study-kit rule" in said
    assert _register_row()["status"] == "declared"
    # The register already records it: nothing written.
    _register(register_rows, status="failed")
    said = _finish(files, tmp_path, monkeypatch, "study", tmp_path / "data" / "item90" / "results.json")
    assert "the register already records item90 (failed): not recorded" in said


# --------------------------------------------------------------------------- a locked store
LOCKED = '{"error": "sqlite3.OperationalError: database is locked"}'


def test_a_fetch_that_found_its_store_locked_is_queued_once_more(queue, files):
    # 2026-11-27: a full-set fetch met another writer on its store, failed, and held everything
    # queued behind it until someone re-queued it by hand. A fetch resumes where it stopped.
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="near", path=queue)
    row, sent = _ran(queue, LOCKED, code=1)
    assert row["status"] == "queued" and row["finished_at"] is None and row["lock_retries"] == 1
    assert "locked" in row["note"] and "once more" in row["note"]
    assert sent == []
    # Not at once: the writer that held the store is likely still at it a minute later.
    assert row["not_before"] == "2026-10-24T20:10"
    _, spawned, _ = _run(queue, "2026-10-24T20:09")
    assert spawned == []
    _, spawned, _ = _run(queue, "2026-10-24T20:10")
    assert len(spawned) == 1


def test_only_a_run_that_exited_badly_is_a_lock_failure():
    row = {"kind": "fetch-chains", "lock_retries": 0}
    said = "exit 1: sqlite3.OperationalError: database is locked"
    assert rq.lock_retry(row, said, 1)
    # A run that exited cleanly and was failed for what it reported is not a lock, whatever it quotes.
    assert not rq.lock_retry(row, "nothing fetched: 2 of 2 refused (database is locked)", 0)


def test_a_second_lock_fails_for_good(queue, files):
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="near", path=queue)
    _ran(queue, LOCKED, code=1)
    row, _ = _ran(queue, LOCKED, code=1, now="2026-10-24T20:10")
    assert row["status"] == "failed" and row["lock_retries"] == 1
    assert (
        row["note"] == "exit 1: sqlite3.OperationalError: database is locked (after being queued once more)"
    )


def test_any_other_failure_of_a_fetch_is_not_retried(queue, files):
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="near", path=queue)
    row, _ = _ran(queue, '{"error": "the terminal is not running"}', code=1)
    assert row["status"] == "failed" and row["lock_retries"] == 0


def test_a_script_that_asks_for_a_decision_says_so_first(queue, files, monkeypatch):
    # A reproduce run whose verdict changed: the note leads with the question, not with its exit.
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    rq.add("reproduce", "script", {}, step="item72", path=queue)
    asked = {"item72": {"said": "a1 fail to pass", "digest": "d"}}
    said = json.dumps({"decision": asked, "error": "needs your decision: item72: a1 fail to pass"})
    row, _ = _ran(queue, said, code=1)
    assert row["status"] == "failed" and row["note"] == "needs your decision: item72: a1 fail to pass"
    assert json.loads(row["result"])["decision"] == asked


def test_a_script_that_found_a_store_locked_is_not_retried(queue, files, monkeypatch):
    # A script is not known to be safe to run twice, so it fails and waits for someone.
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    rq.add("item17", "script", {}, step="study", path=queue)
    row, _ = _ran(queue, LOCKED, code=1)
    assert row["status"] == "failed" and row["lock_retries"] == 0
    assert row["note"] == "exit 1: sqlite3.OperationalError: database is locked"  # never queued again


def test_the_lock_is_known_however_it_is_cased(queue, files):
    rq.add("fullset", "fetch-chains", {"requests": str(files["req"])}, step="near", path=queue)
    row, _ = _ran(queue, '{"error": "OperationalError: Database Is Locked"}', code=1)
    assert row["status"] == "queued" and row["lock_retries"] == 1


def test_an_older_queue_gains_the_lock_retry_count(tmp_path):
    import sqlite3

    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript(rq.SCHEMA.replace("    lock_retries INTEGER NOT NULL DEFAULT 0,\n", ""))
    con.close()
    with rq.connect(p) as conn:
        assert "lock_retries" in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}


# --------------------------------------------------------------------------- a pass that fetched nothing
REFUSED_ALL = (
    '{"asked": 230, "already": 229, "todo": 1, "complete": 0, "empty": 0, "refused": 1, "settled": 0}'
)
REFUSED_AGAIN = (
    '{"asked": 230, "already": 229, "todo": 1, "complete": 0, "empty": 0, "refused": 1, "settled": 1}'
)


def test_a_pass_that_fetched_nothing_is_run_once_more_by_itself(queue, files):
    # Items 57 and 116: the last request was refused, the pass failed, and it took someone queuing
    # it again for the vendor to give the same answer twice and the row to end done.
    rq.add("item17", "fetch-chain-paths", {"requests": str(files["req"])}, step="fetch", path=queue)
    row, sent = _ran(queue, REFUSED_ALL)
    assert row["status"] == "queued" and row["finished_at"] is None and row["repeat_passes"] == 1
    assert row["note"] == "nothing fetched: 1 of 1 requests empty or refused; queued once more to ask again"
    assert row["not_before"] == "2026-10-24T20:10" and sent == []
    # The same answer again: nothing is left the vendor will serve, and the row is done.
    row, _ = _ran(queue, REFUSED_AGAIN, now="2026-10-24T20:10")
    assert row["status"] == "done" and "nothing left the vendor will serve" in row["note"]


def test_a_second_pass_that_fetched_nothing_fails_for_good(queue, files):
    rq.add("item17", "fetch-chain-paths", {"requests": str(files["req"])}, step="fetch", path=queue)
    _ran(queue, REFUSED_ALL)
    row, _ = _ran(queue, REFUSED_ALL, now="2026-10-24T20:10")
    assert row["status"] == "failed" and row["repeat_passes"] == 1
    assert row["note"] == "nothing fetched: 1 of 1 requests empty or refused (asked twice)"


def test_a_repeat_pass_is_for_a_fetch_that_fetched_nothing_and_no_other_failure():
    row = {"kind": "fetch-chain-paths", "repeat_passes": 0}
    said, refused = "nothing fetched: 1 of 1 requests empty or refused", {"refused": 1}
    assert rq.repeat_pass(row, said, 0, refused)
    assert not rq.repeat_pass(row, "fetched SPX, not the row's dataset QQQ", 0, refused)
    assert not rq.repeat_pass(row, "exit 1: nothing fetched: the terminal is not running", 1, refused)
    assert not rq.repeat_pass(row, said, 1, refused)  # a run that exited badly, whatever its note says
    assert not rq.repeat_pass({**row, "repeat_passes": 1}, said, 0, refused)
    assert not rq.repeat_pass({**row, "kind": "script"}, said, 0, refused)


def test_a_pass_whose_answers_were_all_empty_fails_at_once(queue, files):
    # An empty answer is final: a second pass would have nothing left to ask and end done in
    # silence, so the pass that fetched nothing is said the first time.
    rq.add("item17", "fetch-chain-paths", {"requests": str(files["req"])}, step="fetch", path=queue)
    row, _ = _ran(queue, '{"asked": 4, "already": 0, "todo": 4, "complete": 0, "empty": 4, "refused": 0}')
    assert row["status"] == "failed" and row["repeat_passes"] == 0
    assert row["note"] == "nothing fetched: 4 of 4 requests empty or refused"


def test_the_two_reasons_to_run_again_are_counted_apart(queue, files):
    rq.add("item17", "fetch-chain-paths", {"requests": str(files["req"])}, step="fetch", path=queue)
    _ran(queue, LOCKED, code=1)
    row, _ = _ran(queue, REFUSED_ALL, now="2026-10-24T20:10")
    assert row["status"] == "queued" and (row["lock_retries"], row["repeat_passes"]) == (1, 1)


def test_an_older_queue_gains_the_repeat_pass_count(tmp_path):
    import sqlite3

    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript(rq.SCHEMA.replace("    repeat_passes INTEGER NOT NULL DEFAULT 0,\n", ""))
    con.close()
    with rq.connect(p) as conn:
        assert "repeat_passes" in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}


def test_a_finish_notice_names_the_study_and_says_what_it_is_for(files, tmp_path, monkeypatch, register_rows):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    card = {
        "purpose": "Find out whether the rule pays.",
        "hypothesis": "h",
        "hope": "o",
        "if_pass": "p",
        "if_fail": "f",
    }
    register_rows(
        [{"id": 17, "study": "item17", "title": "A rule at the open", "status": "declared", "card": card}]
    )
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)
    sent = []
    rq.run_next(
        path=db,
        now=lambda: _at("2026-10-24T20:00"),
        is_trading_day=_weekday,
        spawn=lambda argv, **kw: _Proc(0, '{\n "complete": 2,\n "stopped": false\n}\n'),
        notify=lambda level, title, msg: sent.append((title, msg)),
    )
    [(title, msg)] = sent
    assert title == "Research task done: A rule at the open (item17/first)"
    assert msg.startswith("Find out whether the rule pays. ")


def test_a_refused_notice_names_the_study(files, tmp_path, monkeypatch, register_rows):
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    register_rows([{"id": 17, "study": "item17", "title": "A rule at the open", "status": "declared"}])
    db = tmp_path / "q.db"
    rq.add("item17", "fetch-chains", {"requests": str(files["req"])}, step="first", path=db)

    def refuse(*a, **k):
        raise rq.Refused("its input moved")

    monkeypatch.setattr(rq, "build_argv", refuse)
    sent = []
    rq.run_next(
        path=db,
        now=lambda: _at("2026-10-24T20:00"),
        is_trading_day=_weekday,
        notify=lambda level, title, msg: sent.append(title),
        licence=lambda: None,
    )
    assert sent == ["Research task refused: A rule at the open (item17/first)"]


def test_the_rows_held_behind_a_dead_prerequisite_are_the_queued_ones_whose_newest_prerequisite_died():
    def r(i, step, status, after=None):
        return {"id": i, "study": "s", "step": step, "status": status, "after": after}

    for dead in rq.DEAD:
        rows = [r(1, "a", "done"), r(5, "a", dead), r(6, "b", "queued", "s/a"), r(7, "c", "running", "s/a")]
        assert [x["id"] for x in rq.held_behind_dead(rows)] == [6], "only a queued row is held"
    revived = [r(1, "a", "failed"), r(5, "a", "done"), r(6, "b", "queued", "s/a")]
    assert rq.held_behind_dead(revived) == [], "the newest row by that name is the one read"
    assert rq.held_behind_dead([r(6, "b", "queued", "s/missing"), r(7, "c", "queued")]) == []


def test_a_stopped_refresh_row_is_as_quiet_as_a_done_one(files, tmp_path, monkeypatch):
    """A fetch its row's own stop-by stopped ends `stopped`: another study's says so, the refresh's not."""
    monkeypatch.setattr(rq, "session_held", lambda state_dir=None: False)
    monkeypatch.setattr(rq, "log_dir", lambda: tmp_path / "logs")
    db = tmp_path / "q.db"
    for study in ("fullset-refresh", "fullset"):
        rq.add(
            study,
            "fetch-chains",
            {"requests": str(files["req"])},
            step="cut",
            stop_by="2026-10-26T12:00",
            path=db,
        )
    when = "2026-10-26T11:59"  # within a minute of the row's own stop-by: it ends stopped, not requeued
    result, _, sent = _run(db, when, out='{"complete": 1, "stopped": true}')
    assert result["status"] == "stopped" and sent == []
    result, _, sent = _run(db, when, out='{"complete": 1, "stopped": true}')
    assert result["status"] == "stopped" and sent == [("INFO", "Research task stopped: fullset/cut")]


def _finished(db, study, step, status, day):
    """A finished row as the runner leaves it, without running anything."""
    with rq.connect(db) as conn:
        cur = conn.execute(
            "INSERT INTO tasks (study, step, kind, args, status, created_at, finished_at)"
            " VALUES (?, ?, 'fetch-chains', '{}', ?, ?, ?)",
            (study, step, status, f"{day}T05:00:00", f"{day}T06:00:00"),
        )
        return cur.lastrowid


def test_pruning_deletes_old_done_rows_but_keeps_what_a_reader_of_the_name_still_needs(tmp_path):
    db = tmp_path / "q.db"
    old, new = "2026-11-01", "2026-12-05"
    s = "fullset-refresh"
    run = [_finished(db, s, "x", "done", old) for _ in range(3)]
    fixed = [_finished(db, s, "y", status, old) for status in ("failed", "done", "cancelled")]
    young = [_finished(db, s, "z", "done", new), _finished(db, s, "z", "done", new)]
    both = [_finished(db, s, "v", status, old) for status in ("failed", "done", "done")]
    other = _finished(db, "item17", "x", "done", old), _finished(db, "item17", "x", "done", old)
    assert rq.prune_done(s, "2026-11-24", db) == 3
    kept = {r["id"] for r in rq.rows(db, limit=100)}
    assert kept == {run[2], *fixed, *young, both[0], both[2], *other}, (
        "an old done row goes unless it is its name's newest done row; a failure, a cancelled row and "
        "a younger row stay; another study's rows are not touched"
    )
    failed = next(r for r in rq.rows(db, limit=100) if r["id"] == fixed[0])
    assert rq.failure_state(failed, rq.rows(db, limit=100)) == {"state": "resolved", "by": fixed[1]}, (
        "the run that resolved a failure is never pruned"
    )

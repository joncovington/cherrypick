"""The morning and evening data runs as ordered pipelines: the job table (membership, order, what
stays a job of its own), and the runner (order, stop on a failure, an independent step that does not
stop the run, a skipped gate, the recorded results, resume, the watchdog's wording)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import exitcodes as ec
from test_jobspec import derive, suite_cfg

from cherrypick.orchestrator import datagaps, jobspec, pipeline, winupdate
from cherrypick.orchestrator import watchdog as wd
from cherrypick.orchestrator.jobspec import JobSpec, PipelineStep

ET = ZoneInfo("America/New_York")
MONDAY = datetime(2026, 8, 10, 6, 0, tzinfo=ET)  # a trading day
SATURDAY = datetime(2026, 8, 8, 6, 0, tzinfo=ET)


def _cfg():
    cfg = suite_cfg()
    cfg["market_report"] = {"universe": True, "screener_greeks": True}
    cfg["manage"] = {"enabled": True}
    return cfg


# ------------------------------------------------------------------------------------ the job table
def test_each_pipeline_derives_once_in_the_declared_order_and_its_members_are_not_jobs():
    flat = {j.id: j for j in derive(_cfg(), pipelines=False)[0]}
    jobs, errors = derive(_cfg(), pipelines=True)
    assert errors == {}
    by_id = {j.id: j for j in jobs}
    for name, members in jobspec.PIPELINES.items():
        job = by_id[name]
        assert [s.id for s in job.steps] == [m[0] for m in members if m[0] in flat]
        assert job.argv[-2:] == ("pipeline", name) and job.kind == jobspec.KIND_DAILY
        assert "network" in job.tags and not job.trading_days_only
        for s in job.steps:
            # Each step is the command the job had: same argv, same gate, same switch.
            assert s.argv == flat[s.id].argv and s.trading_days_only == flat[s.id].trading_days_only
            assert s.enabled == flat[s.id].enabled
            assert s.id not in by_id or s.id in ("market-files", "technicals-earnings-calendar")
    # Every declared member is a real job: a renamed or mistyped id would silently shrink a pipeline.
    declared = {m[0] for members in jobspec.PIPELINES.values() for m in members}
    assert declared <= set(flat)


def test_a_pipeline_starts_with_its_first_step_and_catches_up_for_its_longest():
    by_id = {j.id: j for j in derive(_cfg(), pipelines=True)[0]}
    flat = {j.id: j for j in derive(_cfg(), pipelines=False)[0]}
    for name in jobspec.PIPELINES:
        job = by_id[name]
        live = [s for s in job.steps if s.enabled]
        assert job.at_et == live[0].at_et
        assert job.catchup_minutes == max(s.catchup_minutes for s in live)
        assert job.enabled
    assert by_id["morning-data"].at_et == flat["earnings-dolt-pull"].at_et == "05:30"
    # With the universe on, its rebuild opens the evening; off (as shipped), the dollar volume does.
    assert by_id["evening-data"].at_et == flat["universe-daily"].at_et == "18:00"
    off = _cfg()
    off["market_report"]["universe"] = False
    shipped = {j.id: j for j in derive(off, pipelines=True)[0]}["evening-data"]
    assert shipped.at_et == flat["technicals-dollar-volume"].at_et


def test_the_evening_runs_a_reader_after_the_step_that_writes_what_it_reads():
    """The sector fetch reads the candidates the universe rebuild writes, the watchlist mirrors the
    members it writes, and the earnings moves leave out the names the liquidity verdict holds illiquid."""
    order = [m[0] for m in jobspec.PIPELINES["evening-data"]]
    for writer, reader in (
        ("universe-daily", "technicals-sectors"),
        ("universe-daily", "universe-watchlist"),
        ("technicals-liquidity", "earnings-moves"),
    ):
        assert order.index(writer) < order.index(reader)


def test_every_declared_read_is_of_an_earlier_step_of_the_same_pipeline():
    """A reader ahead of its writer would read last time's file, and a mistyped id would never rerun."""
    assert set(jobspec.STEP_READS) == set(jobspec.PIPELINES)
    for name, reads in jobspec.STEP_READS.items():
        order = [m[0] for m in jobspec.PIPELINES[name]]
        for reader, writers in reads.items():
            assert reader in order and writers and set(writers) <= set(order)
            assert all(order.index(w) < order.index(reader) for w in writers), reader


def test_the_steps_carry_what_they_read_and_the_landings_read_their_fetches():
    steps = {s.id: s for j in derive(_cfg(), pipelines=True)[0] for s in j.steps}
    for reads in jobspec.STEP_READS.values():
        for reader, writers in reads.items():
            if reader in steps:
                assert steps[reader].reads == writers
    # 2027-01-01: these two landings had run before their fetches succeeded.
    assert "technicals-index-bars" in steps["technicals-land"].reads
    assert "fundamentals-sec" in steps["fundamentals-land"].reads
    assert steps["technicals-yahoo-adjusted"].reads == ()


def test_a_late_index_warns_without_stopping_the_morning_and_is_checked_again_when_it_lands():
    """The landing itself would stop every step after it, for one chart; its check does not. The index
    bars landing late runs the landing again, and so the check."""
    steps = {s.id: s for j in derive(_cfg(), pipelines=True)[0] for s in j.steps}
    check = steps["technicals-land-check"]
    assert check.enabled and check.independent and check.reads == ("technicals-land",)
    assert check.argv[-1] == "check-landed"
    for off in ({"index_bars": False}, {"enabled": False}):  # no index is fetched, or nothing lands
        cfg = _cfg()
        cfg["technicals"] = off
        assert not {j.id: j for j in derive(cfg, pipelines=False)[0]}["technicals-land-check"].enabled


def test_the_watchlist_sync_keeps_its_own_switch_inside_the_pipeline():
    cfg = _cfg()  # the universe on, the watchlist's own switch absent
    steps = {s.id: s for j in derive(cfg, pipelines=True)[0] if j.id == "evening-data" for s in j.steps}
    assert steps["universe-daily"].enabled and not steps["universe-watchlist"].enabled
    assert "market_report.universe_watchlist" in steps["universe-watchlist"].enabled_reason


def test_the_steps_that_stop_the_run_are_the_ones_a_later_step_reads():
    by_id = {j.id: j for j in derive(_cfg(), pipelines=True)[0]}
    stops = {name: [s.id for s in by_id[name].steps if not s.independent] for name in jobspec.PIPELINES}
    assert stops["morning-data"] == [
        "technicals-land",
        "technicals-history",
        "technicals-fundamentals",
        "fundamentals-land",
    ]
    assert stops["evening-data"] == [
        "technicals-securities",
        "technicals-iv-rank",
        "technicals-earnings-calendar",
    ]


def test_a_job_that_runs_twice_a_day_gives_one_time_to_the_pipeline_and_keeps_the_other():
    flat = {j.id: j for j in derive(_cfg(), pipelines=False)[0]}
    by_id = {j.id: j for j in derive(_cfg(), pipelines=True)[0]}
    evening = {s.id: s for s in by_id["evening-data"].steps}
    files, cal = flat["market-files"], flat["technicals-earnings-calendar"]
    # market-files: the evening fetch is the step, the morning retry stays a job.
    assert evening["market-files"].at_et == files.times_et[-1]
    assert by_id["market-files"].at_et == files.times_et[0] and not by_id["market-files"].times_et
    assert by_id["market-files"].catchup_minutes == files.slot_catchup_minutes[0]
    # The calendar: the first pass is the step, the late pass stays a job.
    assert evening["technicals-earnings-calendar"].at_et == cal.times_et[0]
    assert by_id["technicals-earnings-calendar"].at_et == cal.times_et[-1]
    assert by_id["technicals-earnings-calendar"].catchup_minutes == cal.slot_catchup_minutes[-1]


def test_a_member_that_is_off_stays_a_step_with_its_reason_and_all_off_disables_the_pipeline():
    cfg = _cfg()
    cfg["capabilities"]["dolt"] = False
    by_id = {j.id: j for j in derive(cfg, pipelines=True)[0]}
    land = next(s for s in by_id["morning-data"].steps if s.id == "technicals-land")
    assert not land.enabled and "dolt" in land.enabled_reason
    # With Dolt off every morning step is off, so the pipeline is listed off with the reason.
    assert not by_id["morning-data"].enabled and "every step is off" in by_id["morning-data"].enabled_reason
    # One step off leaves the pipeline on and the step skipped at run time.
    only = jobspec.fold_pipelines(
        [
            JobSpec(
                id="technicals-land",
                argv=("x",),
                kind="daily",
                at_et="06:15",
                enabled=False,
                enabled_reason="no",
            ),
            JobSpec(id="technicals-report", argv=("y",), kind="daily", at_et="06:30"),
        ],
        "pw",
        "run.py",
    )
    assert [j.id for j in only] == ["morning-data"] and only[0].enabled and only[0].at_et == "06:30"
    assert [s.enabled for s in only[0].steps] == [False, True]


def test_the_old_job_ids_are_gone_so_the_supervisor_prunes_their_rows():
    ids = {j.id for j in derive(_cfg(), pipelines=True)[0]}
    gone = {m[0] for members in jobspec.PIPELINES.values() for m in members if m[2] is None}
    assert not gone & ids


def test_the_winupdate_span_covers_the_steps_not_only_the_start():
    jobs = derive(_cfg(), pipelines=True)[0]
    times = winupdate.times_from_specs(jobs)
    assert "20:15" in times  # the last evening step
    rows = {
        "evening-data": {"schedule": "daily 18:35 ET, 12 steps in order", "step_times": ["18:35", "20:15"]}
    }
    assert sorted(winupdate.job_times(rows)) == ["18:35", "18:35", "20:15"]


# ------------------------------------------------------------------------------------ the runner
def _spec(*steps, name="pipe"):
    return JobSpec(id=name, argv=("py", "run.py", "pipeline", name), kind="daily", at_et="06:00", steps=steps)


def _step(step_id, at="06:00", **kw):
    return PipelineStep(id=step_id, argv=("py", f"{step_id}.py"), at_et=at, **kw)


class Fake:
    """A spawn that records the order and answers each step's exit code (default 0)."""

    def __init__(self, codes=None, tails=None):
        self.codes, self.tails, self.ran = codes or {}, tails or {}, []

    def __call__(self, step, log):
        self.ran.append(step.id)
        if step.id in self.tails:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(self.tails[step.id], encoding="utf-8")
        return self.codes.get(step.id, 0)


def _run(spec, fake, now=MONDAY, **kw):
    clock = {"now": now}
    slept = kw.pop("slept", [])

    def sleep(seconds):
        slept.append(seconds)
        clock["now"] += timedelta(seconds=seconds)

    return pipeline.run(
        spec.id, {"timezone": "America/New_York"}, spec=spec, now_fn=lambda: clock["now"], sleep=sleep,
        spawn=fake, holidays=set(), **kw,
    )  # fmt: skip


def _dolt_step(step_id="technicals-earnings-calendar", at="06:00", **kw):
    argv = ("py", "-m", "cherrypick.technicals", "earnings-calendar")
    return PipelineStep(id=step_id, argv=argv, at_et=at, **kw)


@pytest.fixture
def dolt(monkeypatch):
    """A kept Dolt server whose answer the test sets; the early-run requests it was sent."""
    from cherrypick.orchestrator import supervisor

    state = {"up": False, "answers": [], "asked": []}

    def answers(host, port):
        return state["answers"].pop(0) if state["answers"] else state["up"]

    monkeypatch.setattr(supervisor, "dolt_server", lambda cfg: ("127.0.0.1", 3306, "earnings-dolt"))
    monkeypatch.setattr(supervisor, "dolt_answers", answers)
    monkeypatch.setattr(supervisor, "request_run", lambda job, by: state["asked"].append(job))
    return state


def test_a_step_that_reads_dolt_waits_for_the_server_and_asks_for_it(dolt):
    spec = _spec(_step("a"), _dolt_step())
    slept: list[float] = []
    dolt["answers"] = [False, False, True]
    fake = Fake()
    doc = _run(spec, fake, slept=slept)
    assert fake.ran == ["a", "technicals-earnings-calendar"] and doc["result"] == "ok"
    assert slept == [pipeline.DOLT_POLL_SECONDS] * 2  # a never waited; the Dolt step waited two polls
    assert dolt["asked"] == ["earnings-dolt"]


def test_a_dolt_step_runs_anyway_once_the_wait_is_over(dolt):
    spec = _spec(_dolt_step())
    slept: list[float] = []
    fake = Fake(codes={"technicals-earnings-calendar": 1})
    doc = _run(spec, fake, slept=slept)
    assert fake.ran == ["technicals-earnings-calendar"]  # its own failure, not the pipeline's hang
    assert sum(slept) == pipeline.DOLT_WAIT_SECONDS
    assert doc["failed_step"] == "technicals-earnings-calendar"
    # Asked again inside each request's two-minute life, not once and forgotten.
    assert len(dolt["asked"]) == 1 + pipeline.DOLT_WAIT_SECONDS // 105


def test_the_dolt_wait_is_one_allowance_for_the_whole_run(dolt):
    """A server that stays down delays the run once, not once per step that reads it."""
    ind = {"independent": True}
    spec = _spec(
        _dolt_step("land", **ind), _step("b"), _dolt_step("history", **ind), _dolt_step("calendar", **ind)
    )
    slept: list[float] = []
    fake = Fake(codes={"land": 1, "history": 1, "calendar": 1})
    _run(spec, fake, slept=slept)
    assert fake.ran == ["land", "b", "history", "calendar"]
    assert sum(slept) == pipeline.DOLT_WAIT_SECONDS  # all of it spent on the first, none after


def test_what_one_step_spends_waiting_comes_off_the_next_steps(dolt):
    spec = _spec(_dolt_step("land"), _dolt_step("history"))
    slept: list[float] = []
    dolt["answers"] = [False] + [False] * 3 + [True]  # the first step's wait: four polls, one minute
    _run(spec, Fake(), slept=slept)
    assert sum(slept) == pipeline.DOLT_WAIT_SECONDS  # 60 s, then the rest of the allowance


def test_no_step_waits_while_the_dolt_server_answers(dolt):
    dolt["up"] = True
    slept: list[float] = []
    _run(_spec(_dolt_step()), Fake(), slept=slept)
    assert slept == [] and dolt["asked"] == []


def test_the_steps_run_in_order_and_each_result_is_recorded():
    spec = _spec(_step("a"), _step("b"), _step("c"))
    fake = Fake()
    doc = _run(spec, fake)
    assert fake.ran == ["a", "b", "c"] and doc["result"] == "ok" and doc["failed_step"] is None
    assert [(s["id"], s["status"], s["exit_code"]) for s in doc["steps"]] == [
        ("a", "ok", 0),
        ("b", "ok", 0),
        ("c", "ok", 0),
    ]
    assert all(isinstance(s["seconds"], float) for s in doc["steps"])
    assert pipeline.load_state("pipe")["result"] == "ok"  # the same record, on disk
    assert pipeline.summary("pipe")["steps"][0] == {
        "id": "a",
        "status": "ok",
        "exit_code": 0,
        "seconds": doc["steps"][0]["seconds"],
    }


def test_a_failed_step_stops_the_run_and_the_rest_are_not_run():
    spec = _spec(_step("a"), _step("b"), _step("c"))
    fake = Fake(codes={"b": 3}, tails={"b": "Traceback\nValueError: no file for 2026-08-10\n"})
    doc = _run(spec, fake)
    assert fake.ran == ["a", "b"]  # c never starts
    assert [s["status"] for s in doc["steps"]] == ["ok", "failed", "not_run"]
    assert doc["result"] == "failed" and doc["failed_step"] == "b"
    failed = doc["steps"][1]
    assert failed["exit_code"] == 3 and "ValueError: no file" in failed["stderr_tail"]
    assert "stopped after b failed" in doc["steps"][2]["reason"]


def test_an_independent_failure_is_recorded_and_the_run_carries_on():
    spec = _spec(_step("a", independent=True), _step("b"))
    fake = Fake(codes={"a": 1})
    doc = _run(spec, fake)
    assert fake.ran == ["a", "b"]
    assert [s["status"] for s in doc["steps"]] == ["failed", "ok"]
    assert doc["result"] == "failed" and doc["failed_step"] == "a"  # still a failed run: the exit says so


class Flaky(Fake):
    """A spawn whose `market-files` fails its first `fails` tries; it notes the time of each."""

    def __init__(self, fails):
        super().__init__()
        self.fails, self.at = fails, []

    def __call__(self, step, log):
        super().__call__(step, log)
        if step.id != "market-files":
            return 0
        self.at.append(pipeline.load_state("pipe")["steps"][0]["started_at"][11:16])
        return 1 if len(self.at) <= self.fails else 0


def _evening(**kw):
    kw = {"independent": True, "retry_before": "20:15", **kw}
    return _spec(
        _step("market-files", "18:45", **kw), _step("b", "19:00"), _step("c", "19:45"), _step("d", "20:15")
    )


EVENING = MONDAY.replace(hour=18, minute=45)


def test_a_failed_fetch_is_tried_again_between_later_steps_while_its_window_is_open():
    """2026-12-31: the network dropped at 18:45, and the next try came after the last step, at 21:03,
    when the SPX risk reversal could no longer be read."""
    fake = Flaky(fails=2)
    doc = _run(_evening(), fake, now=EVENING)
    assert fake.ran == ["market-files", "b", "market-files", "market-files", "c", "d"]
    assert fake.at == ["18:45", "19:05", "19:25"]
    assert doc["result"] == "ok" and doc["failed_step"] is None
    first = doc["steps"][0]
    assert first["status"] == "ok" and first["retries"] == 2 and "stderr_tail" not in first


def test_a_fetch_that_keeps_failing_is_not_tried_at_or_after_its_last_time():
    fake = Flaky(fails=99)
    doc = _run(_evening(), fake, now=EVENING)
    assert fake.at == ["18:45", "19:05", "19:25", "19:45", "20:05"]
    assert fake.ran[-1] == "d" and doc["result"] == "failed" and doc["failed_step"] == "market-files"
    # Started past the window (a late catch-up), one try and no more.
    late = Flaky(fails=99)
    _run(_evening(), late, now=MONDAY.replace(hour=20, minute=30), fresh=True)
    assert len(late.at) == 1


def test_a_due_retry_is_dropped_when_a_long_step_runs_past_its_last_time():
    clock = {"now": EVENING}

    class Long(Flaky):
        def __call__(self, step, log):
            if step.id == "c":
                clock["now"] = EVENING.replace(hour=20, minute=20)
            return super().__call__(step, log)

    fake = Long(fails=99)

    def sleep(seconds):
        clock["now"] += timedelta(seconds=seconds)

    spec = _spec(
        _step("market-files", "18:45", independent=True, retry_before="20:15"),
        _step("c", "18:45"),
        _step("d", "20:15"),
    )
    pipeline.run(
        spec.id, {"timezone": "America/New_York"}, spec=spec, now_fn=lambda: clock["now"], sleep=sleep,
        spawn=fake, holidays=set(),
    )  # fmt: skip
    assert fake.ran == ["market-files", "c", "d"]


def test_only_a_step_given_a_last_time_is_tried_again_inside_the_run():
    fake = Flaky(fails=99)
    _run(_evening(retry_before=None), fake, now=EVENING)
    assert fake.at == ["18:45"]


def test_market_files_retries_until_the_window_its_script_reads_the_risk_reversal_in_closes():
    steps = {s.id: s for j in derive(_cfg(), pipelines=True)[0] for s in j.steps}
    assert {i for i, s in steps.items() if s.retry_before} == set(jobspec.RETRY_IN_RUN_BEFORE)
    assert all(steps[i].independent for i in jobspec.RETRY_IN_RUN_BEFORE)
    script = (Path(__file__).resolve().parents[3] / "scripts" / "fetch_market_files.py").read_text("utf-8")
    h, m = steps["market-files"].retry_before.split(":")
    assert f"RR_OVERNIGHT_OPENS = dt_time({int(h)}, {int(m)})" in script


def test_a_step_that_is_off_or_gated_out_today_is_skipped_not_failed():
    spec = _spec(
        _step("off", enabled=False, enabled_reason="disabled in config (x)"),
        _step("weekday", trading_days_only=True),
        _step("every"),
    )
    fake = Fake()
    doc = _run(spec, fake, now=SATURDAY)
    assert fake.ran == ["every"]
    assert [s["status"] for s in doc["steps"]] == ["skipped", "skipped", "ok"]
    assert (
        doc["steps"][0]["reason"] == "disabled in config (x)"
        and doc["steps"][1]["reason"] == "not a trading day"
    )
    assert doc["result"] == "ok"
    fake = Fake()
    assert _run(spec, fake, now=MONDAY)["steps"][1]["status"] == "ok" and "weekday" in fake.ran


def test_a_step_waits_for_its_own_time_but_not_when_it_is_already_past():
    spec = _spec(_step("a", at="06:00"), _step("b", at="06:30"), _step("c", at="06:10"))
    slept = []
    _run(spec, Fake(), slept=slept)
    assert slept == [1800.0]  # b waits half an hour; c's time has passed by then
    slept = []
    late = _spec(_step("a", at="23:50"), _step("b", at="23:55"))
    _run(late, Fake(), now=datetime(2026, 8, 10, 23, 40, tzinfo=ET), slept=slept)
    assert slept == [600.0, 300.0]


def test_a_retry_resumes_at_the_failed_step_and_fresh_starts_over():
    spec = _spec(_step("a"), _step("b"), _step("c"))
    _run(spec, Fake(codes={"b": 1}))
    fake = Fake()
    doc = _run(spec, fake)
    assert fake.ran == ["b", "c"]  # a is ok from the earlier run
    assert doc["result"] == "ok" and doc["resumed"] is True
    assert doc["steps"][0]["status"] == "ok" and "earlier run" in doc["steps"][0]["reason"]
    fake = Fake()
    _run(spec, fake)  # the last run finished ok: a new run is a whole one
    assert fake.ran == ["a", "b", "c"]
    _run(spec, Fake(codes={"b": 1}))
    fake = Fake()
    _run(spec, fake, fresh=True)
    assert fake.ran == ["a", "b", "c"]
    # Yesterday's failure does not shape today's run.
    _run(spec, Fake(codes={"a": 1}))
    fake = Fake()
    _run(spec, fake, now=MONDAY + timedelta(days=1))
    assert fake.ran == ["a", "b", "c"]


def _chain(**kw):
    """A fetch, the landing that reads it, a reader of the landing, and a step that reads neither."""
    return _spec(
        _step("fetch", independent=True),
        _step("land", reads=("fetch",)),
        _step("reader", reads=("land",), independent=True, **kw),
        _step("other", independent=True),
    )


def test_a_fetch_that_works_on_a_retry_runs_what_read_it_again():
    """2027-01-01: the index bars and SEC files came on the retry, and the landings that read them
    were skipped as "ok in the earlier run today", so the stores stayed a session behind."""
    first = Fake(codes={"fetch": 1})
    _run(_chain(), first)
    assert first.ran == ["fetch", "land", "reader", "other"]
    fake = Fake()
    doc = _run(_chain(), fake)
    assert fake.ran == ["fetch", "land", "reader"]  # each once, in order; other read nothing new
    assert doc["result"] == "ok"
    by_id = {s["id"]: s for s in doc["steps"]}
    assert by_id["land"]["reason"] == "reads fetch, which was fetched again"
    assert by_id["reader"]["reason"] == "reads land, which was fetched again"
    assert by_id["other"]["reason"] == "ok in the earlier run today"


def test_a_fetch_that_still_fails_runs_no_reader_again():
    _run(_chain(), Fake(codes={"fetch": 1}))
    fake = Fake(codes={"fetch": 1})
    _run(_chain(), fake)
    assert fake.ran == ["fetch"]


def test_a_reader_that_is_off_or_gated_out_is_not_run_again():
    for kw in ({"enabled": False, "enabled_reason": "off"}, {"trading_days_only": True}):
        _run(_chain(), Fake(codes={"fetch": 1}), now=SATURDAY, fresh=True)
        fake = Fake()
        doc = _run(_chain(**kw), fake, now=SATURDAY)
        assert fake.ran == ["fetch", "land"]
        assert doc["steps"][2]["status"] == "skipped"


def test_a_reader_that_fails_when_run_again_stops_the_run_like_any_step():
    _run(_chain(), Fake(codes={"fetch": 1}))
    fake = Fake(codes={"land": 2})
    doc = _run(_chain(), fake)
    assert fake.ran == ["fetch", "land"]
    assert doc["failed_step"] == "land"
    assert [s["status"] for s in doc["steps"]] == ["ok", "failed", "not_run", "not_run"]


def _healing_evening(**land):
    return _spec(
        _step("market-files", "18:45", independent=True, retry_before="20:15"),
        _step("land", "18:50", reads=("market-files",), **land),
        _step("reader", "18:55", reads=("land",), independent=True),
        _step("other", "18:55", independent=True),
        _step("late", "20:15", reads=("market-files",)),
    )


def test_a_fetch_that_works_on_a_retry_inside_the_run_runs_its_earlier_readers_again():
    fake = Flaky(fails=1)
    doc = _run(_healing_evening(), fake, now=EVENING)
    assert fake.ran == ["market-files", "land", "reader", "other", "market-files", "land", "reader", "late"]
    assert doc["result"] == "ok"
    by_id = {s["id"]: s for s in doc["steps"]}
    assert by_id["land"]["reason"] == "reads market-files, which was fetched again"
    assert "reason" not in by_id["late"]  # its first run today


def test_a_reader_that_failed_on_the_old_file_runs_again_inside_the_run():
    class Old(Flaky):
        def __call__(self, step, log):
            code = super().__call__(step, log)
            return 1 if step.id == "land" and len(self.at) < 2 else code

    doc = _run(_healing_evening(independent=True), fake := Old(fails=1), now=EVENING)
    assert fake.ran.count("land") == 2 and doc["result"] == "ok"


def test_a_reader_that_fails_when_run_again_inside_the_run_stops_the_run():
    class Breaks(Flaky):
        def __call__(self, step, log):
            code = super().__call__(step, log)
            return 2 if step.id == "land" and len(self.at) == 2 else code

    slept: list[float] = []
    doc = _run(_healing_evening(), fake := Breaks(fails=1), now=EVENING, slept=slept)
    assert sum(slept) == 20 * 60  # it ends there, and does not wait for 20:15 first
    assert fake.ran == ["market-files", "land", "reader", "other", "market-files", "land"]
    assert doc["failed_step"] == "land"
    late = doc["steps"][-1]
    assert late["status"] == "not_run" and "land failed" in late["reason"]
    # The reader of the landing is still owed its run, so a resume does both.
    fake = Fake()
    _run(_healing_evening(), fake, now=EVENING.replace(hour=20, minute=20))
    assert fake.ran[:2] == ["land", "reader"] and "late" in fake.ran


def test_a_run_killed_before_a_reader_ran_again_still_owes_it():
    class Killed(Exception):
        pass

    class Kill(Flaky):
        def __call__(self, step, log):
            if step.id == "land" and len(self.at) == 2:
                raise Killed
            return super().__call__(step, log)

    with pytest.raises(Killed):
        _run(_healing_evening(), Kill(fails=1), now=EVENING)
    saved = {s["id"]: s["status"] for s in pipeline.load_state("pipe")["steps"]}
    assert saved["market-files"] == "ok" and saved["land"] != "ok"
    fake = Fake()
    _run(_healing_evening(), fake, now=EVENING.replace(hour=19, minute=10))
    assert fake.ran[:2] == ["land", "reader"] and "market-files" not in fake.ran


def test_the_stderr_names_the_pipeline_and_the_step_and_the_last_line_is_the_one_that_stopped_it():
    spec = _spec(_step("soft", independent=True), _step("hard"), _step("after"))
    doc = _run(spec, Fake(codes={"soft": 1, "hard": 2}, tails={"hard": "boom: secret ****1234"}))
    lines = pipeline.report_lines(doc)
    assert lines[0] == "pipeline pipe: not run: after"
    assert lines[-1].startswith("pipeline pipe: step hard failed (exit 2): boom")
    assert any("step soft failed (exit 1)" in ln for ln in lines)
    assert pipeline.failure_text("pipe").startswith("step hard (exit 2: boom")


def test_an_unknown_pipeline_is_a_failed_run_not_an_exception():
    doc = pipeline.run(
        "nope", {"timezone": "America/New_York"}, spec=None, now_fn=lambda: MONDAY, holidays=set()
    )
    assert doc["result"] == "failed" and "no pipeline" in doc["error"]


def test_a_step_that_cannot_start_fails_with_127(tmp_path):
    step = PipelineStep(id="x", argv=("definitely-not-a-program-xyz",), at_et="06:00")
    assert pipeline.spawn_step(step, tmp_path / "x.log") == 127
    assert "could not start" in (tmp_path / "x.log").read_text()


# -------------------------------------------------------------------------- what an exit code says
@pytest.fixture
def read(monkeypatch):
    """Opt step ids in, as `jobspec.EXIT_CODES_READ` does for a script that exits with the codes."""
    return lambda *ids: monkeypatch.setattr(jobspec, "EXIT_CODES_READ", frozenset(ids))


def _steps(doc):
    return {s["id"]: s for s in doc["steps"]}


@pytest.mark.parametrize("code", [2, 65, 69, 75, 80, 81])
def test_a_step_that_has_not_opted_in_fails_as_any_other_whatever_its_code(code):
    """A guard: 2 and 3 mean other things in many scripts, and no script exits with the rest by plan."""
    spec = _spec(_step("a", independent=True, catchup_minutes=600), _step("b"))
    doc = _run(spec, Fake(codes={"a": code}))
    a = _steps(doc)["a"]
    assert a["status"] == "failed" and "class" not in a
    assert doc["exit_code"] == 1  # the supervisor retries it
    fake = Fake()
    assert _run(spec, fake)["exit_code"] == 0 and fake.ran == ["a"]


@pytest.mark.parametrize("code, word", [(2, "usage"), (65, "data disagrees")])
def test_a_step_whose_retry_would_say_the_same_is_not_run_again_that_day(read, code, word):
    read("check")
    spec = _spec(_step("a"), _step("check", independent=True), _step("b"))
    doc = _run(spec, Fake(codes={"check": code}))
    assert doc["exit_code"] == 65 and _steps(doc)["check"]["class"] == word
    fake = Fake()
    doc = _run(spec, fake)
    assert fake.ran == [] and doc["exit_code"] == 65 and doc["failed_step"] == "check"
    assert _steps(doc)["check"]["status"] == "failed"
    assert _steps(doc)["check"]["reason"] == f"not tried again today ({word})"
    fake = Fake()
    _run(spec, fake, fresh=True)
    assert fake.ran == ["a", "check", "b"]


def test_a_settled_failure_runs_again_when_what_it_reads_is_fetched_again(read):
    read("land")
    _run(_chain(), Fake(codes={"fetch": 1, "land": 65}))
    fake = Fake()
    doc = _run(_chain(), fake)
    assert fake.ran == ["fetch", "land", "reader", "other"] and doc["exit_code"] == 0


def test_a_settled_step_that_is_not_independent_still_stops_the_next_run(read):
    read("land")
    _run(_chain(), Fake(codes={"land": 65}))
    fake = Fake()
    doc = _run(_chain(), fake)
    assert fake.ran == [] and _steps(doc)["reader"]["status"] == "not_run" and doc["exit_code"] == 65


class Source(Flaky):
    """Like `Flaky`, with the exit code the first tries give."""

    def __init__(self, fails, code):
        super().__init__(fails)
        self.code = code

    def __call__(self, step, log):
        return self.code if super().__call__(step, log) else 0


@pytest.mark.parametrize("code", [69, 75])
def test_a_step_waiting_for_its_source_is_tried_between_later_steps_until_its_catch_up_ends(read, code):
    read("market-files")
    # 18:45 plus 45 minutes: the 19:05 and 19:25 tries fit, one at 19:45 does not.
    fake = Source(fails=9, code=code)
    doc = _run(_evening(retry_before=None, catchup_minutes=45), fake, now=EVENING)
    assert fake.at == ["18:45", "19:05", "19:25"]
    assert doc["exit_code"] == 65  # 20:15: its time is over, so the run is not started again for it


def test_the_earlier_of_the_two_last_times_ends_the_waiting(read):
    read("market-files")
    fake = Source(fails=9, code=75)
    _run(_evening(retry_before="19:10", catchup_minutes=600), fake, now=EVENING)
    assert fake.at == ["18:45", "19:05"]


def test_a_run_with_a_step_still_waiting_exits_source_down_and_the_next_run_tries_it(read):
    read("fetch")
    spec = _spec(_step("fetch", independent=True, catchup_minutes=600), _step("b"))
    doc = _run(spec, Fake(codes={"fetch": 75}))
    assert doc["exit_code"] == 75 and _steps(doc)["fetch"]["class"] == "source down"
    fake = Fake()
    assert _run(spec, fake)["exit_code"] == 0 and fake.ran == ["fetch"]
    # A failure that can be retried outranks the wait.
    _run(spec, Fake(codes={"fetch": 75, "b": 1}), fresh=True)
    assert pipeline.load_state("pipe")["exit_code"] == 1


def test_a_step_past_its_last_time_is_not_tried_by_a_later_run(read):
    read("fetch")
    spec = _spec(_step("fetch", independent=True, catchup_minutes=60), _step("b"))
    _run(spec, Fake(codes={"fetch": 75}), now=MONDAY.replace(hour=6, minute=30))
    fake = Fake()
    doc = _run(spec, fake, now=MONDAY.replace(hour=7, minute=30))
    assert fake.ran == [] and doc["exit_code"] == 65


def test_a_wait_that_crosses_midnight_keeps_the_last_time_of_the_day_it_began(read):
    read("fetch")
    spec = _spec(_step("fetch", "23:00", independent=True, catchup_minutes=30), _step("b", "23:00"))
    clock = [MONDAY.replace(hour=23), MONDAY.replace(hour=23) + timedelta(hours=2)]

    class Long(Fake):
        def __call__(self, step, log):
            if step.id == "b":
                clock.pop(0)
            return super().__call__(step, log)

    doc = pipeline.run(
        "pipe", {}, spec=spec, now_fn=lambda: clock[0], spawn=Long({"fetch": 75}), holidays=set()
    )
    assert doc["exit_code"] == 65


def test_a_partial_fetch_is_retried_and_its_later_success_runs_its_readers_again(read):
    read("fetch")
    tails = {"fetch": "two names failed\n" + ec.outcome_line({"SPX": 0, "NDX": 1}, missing=["NDX"] * 200)}
    doc = _run(_chain(), Fake(codes={"fetch": 80}, tails=tails))
    fetch = _steps(doc)["fetch"]
    assert doc["exit_code"] == 1 and fetch["class"] == "partial"
    assert fetch["outcome"]["missing"] == ["NDX"] * 200  # whole, however long the line
    assert fetch["stderr_tail"] == "two names failed"  # and never in place of what the step said
    fake = Fake()
    doc = _run(_chain(), fake)
    assert fake.ran == ["fetch", "land", "reader"]
    assert "class" not in _steps(doc)["fetch"] and "outcome" not in _steps(doc)["fetch"]


def test_lost_data_is_recorded_once_and_is_neither_a_failure_nor_tried_again(read):
    read("fetch")
    tails = {"fetch": ec.outcome_line({"vix": 0, "risk-reversal": 81}, said={"risk-reversal": "past 20:15"})}
    lost = Fake(codes={"fetch": 81, "other": 1}, tails=tails)
    doc = _run(_chain(), lost)
    assert _steps(doc)["fetch"]["status"] == "lost" and doc["failed_step"] == "other"
    fake = Fake()
    doc = _run(_chain(), fake)
    assert fake.ran == ["other"] and doc["result"] == "ok" and doc["exit_code"] == 0
    assert _steps(doc)["fetch"]["status"] == "lost"
    _run(_chain(), Fake(codes={"fetch": 81}, tails=tails))  # a whole new run the same day
    assert datagaps.load() == [
        {"job": "fetch", "part": "risk-reversal", "day": "2026-08-10", "said": "past 20:15"}
    ]


def test_a_fetch_that_ends_lost_on_a_retry_still_feeds_its_readers(read):
    """Lost outranks nothing but done, so everything else the step fetches has landed."""
    read("fetch")
    _run(_chain(), Fake(codes={"fetch": 1}))
    fake = Fake(codes={"fetch": 81})
    _run(_chain(), fake)
    assert fake.ran == ["fetch", "land", "reader"]


def test_a_number_outside_the_table_is_a_plain_failure_even_when_codes_are_read(read):
    read("a")
    doc = _run(_spec(_step("a")), Fake(codes={"a": 3}))
    assert doc["exit_code"] == 1 and _steps(doc)["a"]["class"] == "failed"


def test_the_stderr_and_the_finding_say_the_class(read):
    read("a")
    doc = _run(_spec(_step("a", catchup_minutes=600)), Fake(codes={"a": 75}, tails={"a": "no route"}))
    assert pipeline.report_lines(doc)[-1] == "pipeline pipe: step a failed (exit 75, source down): no route"
    assert pipeline.failure_text("pipe") == "step a (exit 75, source down: no route)"
    assert pipeline.summary("pipe")["steps"][0]["class"] == "source down"


def test_every_id_whose_codes_are_read_is_a_fixed_time_job_or_step_with_a_window():
    """The window is what ends the waiting for a source that stays down."""
    jobs = {j.id: j for j in derive(_cfg(), pipelines=True)[0]}
    steps = {s.id: s for j in jobs.values() for s in j.steps}
    # Exactly the jobs whose script exits with them: one left out is retried as a plain failure for ever.
    scripts = Path(__file__).resolve().parents[3] / "scripts"
    says = {"technicals-adjust-check", "technicals-land-check"}  # commands of the package, not scripts
    # One script with six modes, of which only the market-hours readings exit with them.
    hours_only = {"measure", "income", "skate"}
    for job_id, spec in {**jobs, **steps}.items():
        for name in {Path(a).name for a in spec.argv if a.endswith(".py")}:
            if name == "fetch_screener_greeks.py" and not hours_only & set(spec.argv):
                continue
            if (scripts / name).is_file() and "exitcodes.report(" in (scripts / name).read_text("utf-8"):
                says.add(job_id)
    assert says | set(jobspec.PIPELINES) == jobspec.EXIT_CODES_READ
    for job_id in jobspec.EXIT_CODES_READ:
        if job_id in jobs:
            assert jobspec.is_fixed_time(jobs[job_id]), job_id
        else:
            assert job_id in steps, f"{job_id} is no job and no step"
        spec = jobs.get(job_id) or steps[job_id]
        assert spec.catchup_minutes or getattr(spec, "slot_catchup_minutes", ()), job_id
    assert set(jobspec.PIPELINES) <= jobspec.EXIT_CODES_READ  # or a morning that ends 65 runs three times


# ------------------------------------------------------------------------------------ the watchdog
def test_the_failed_job_finding_names_the_pipeline_and_the_step():
    now = datetime(2026, 8, 10, 7, 0, tzinfo=ET)
    row = {
        "kind": "daily",
        "enabled": True,
        "last_exit_code": 1,
        "last_exit_at": (now - timedelta(minutes=5)).astimezone(ZoneInfo("UTC")).isoformat(),
        "last_fire_day": "2026-08-10",
        "last_error": "pipeline morning-data: step technicals-land failed (exit 2): no clone",
        "steps": {
            "result": "failed",
            "failed_step": "technicals-land",
            "steps": [
                {"id": "earnings-dolt-pull", "status": "ok", "exit_code": 0},
                {"id": "technicals-land", "status": "failed", "exit_code": 2},
            ],
        },
    }
    findings = wd._fixed_time_job_findings({"morning-data": row}, now)
    failed = next(f for f in findings if f.key == "jobs.failed")
    assert "morning-data step technicals-land (exit 2" in failed.message
    plain = dict(row)
    plain.pop("steps")
    other = next(f for f in wd._fixed_time_job_findings({"some-job": plain}, now) if f.key == "jobs.failed")
    assert "some-job (exit 1" in other.message


def test_the_supervisor_keeps_the_per_step_results_in_the_registry_row(monkeypatch):
    from cherrypick.orchestrator import supervisor

    spec = _spec(_step("a"))
    monkeypatch.setattr(
        pipeline, "summary", lambda name: {"result": "failed", "failed_step": "a", "steps": []}
    )
    sup = supervisor.Supervisor({"timezone": "America/New_York", "modules": {}})
    st: dict = {}
    sup._record_exit(spec, st, 1)
    assert st["steps"]["failed_step"] == "a"
    plain: dict = {}
    sup._record_exit(JobSpec(id="j", argv=("x",), kind="daily", at_et="06:00"), plain, 1)
    assert "steps" not in plain


def test_pipeline_ids_retry_inside_their_window():
    for name in jobspec.PIPELINES:
        assert jobspec.RETRY_ON_FAILURE[name] == 2


def test_a_pipeline_must_have_distinct_steps():
    with pytest.raises(ValueError):
        _spec(_step("a"), _step("a"))


def test_a_source_that_comes_back_after_the_in_run_tries_end_is_still_fetched_that_evening(read):
    """market-files has nine sources and only one is gone at 20:15. When the network returns later, the
    next run fetches the other eight and the security list, which reads them, is built again."""
    read("market-files")
    spec = _evening(catchup_minutes=600)
    doc = _run(spec, Source(fails=99, code=75), now=EVENING)
    # A failure, not a wait: two more runs, not one every ten minutes of the night for all nine sources.
    assert doc["exit_code"] == 1
    fake = Fake()
    again = _run(spec, fake, now=EVENING.replace(hour=21, minute=5))
    assert fake.ran == ["market-files"] and again["exit_code"] == 0


def test_a_part_lost_beside_one_that_is_down_is_recorded_though_the_step_still_waits(read):
    from cherrypick.core import exitcodes as ec

    read("a")
    spec = _spec(_step("a", independent=True, catchup_minutes=600))
    tails = {"a": ec.outcome_line({"rr": 81, "vix": 75}, days={"rr": "2026-12-31"})}
    doc = _run(spec, Fake(codes={"a": 75}, tails=tails))
    assert doc["exit_code"] == 75
    assert [(r["part"], r["day"]) for r in datagaps.load()] == [("rr", "2026-12-31")]

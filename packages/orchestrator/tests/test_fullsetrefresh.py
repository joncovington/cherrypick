"""The full set's nightly refresh (#1769, `fullsetrefresh`): the set's chain queued again through the last
finished session, quietly, at the set's priority; never over a set row still at work, never twice for
one session, and a night held behind a failure cancelled and queued again."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from cherrypick.orchestrator import fullsetrefresh as fr
from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import studychain

ROOT = Path(__file__).resolve().parents[3]
TUESDAY = date(2026, 12, 8)


@pytest.fixture
def setup(tmp_path):
    results = tmp_path / "fullset"
    results.mkdir()
    (results / "paths.json").write_text("{}", encoding="utf-8")
    calls = {"plan": [], "queued": [], "cancelled": [], "pruned": []}
    queue = {"fullset": [], fr.STUDY: []}

    def plan(args):
        calls["plan"].append(args)
        return {"through": args[-1], "additions": {"ABC": "2026-06-01"}}

    def queue_rows(rows, study):
        calls["queued"].append((rows, study))
        return {"ok": True, "added": [{"id": i} for i, _ in enumerate(rows, start=100)]}

    def cancel(task):
        calls["cancelled"].append(task)
        return {"ok": True, "id": task}

    def go(**kw):
        args = dict(
            today=TUESDAY,
            plan=plan,
            feature=lambda: {"available": True},
            rows=lambda study=None, limit=200: queue[study][:limit],
            queue_rows=queue_rows,
            cancel=cancel,
            prune=lambda study, before: 0,
            state=tmp_path / "state.json",
            results=results,
            root=ROOT,
        )
        return fr.run(**{**args, **kw})

    return go, calls, queue, tmp_path


def _row(i, step, status, after=None, study=fr.STUDY):
    return {"id": i, "study": study, "step": step, "status": status, "after": after}


def test_the_night_queues_the_sets_chain_without_its_probe_then_each_addition_once(setup):
    go, calls, _, tmp = setup
    out = go()
    assert out["ok"] and out["through"] == "2026-12-07" and out["additions"] == ["ABC"]
    assert calls["plan"] == [["plan", "--through", "2026-12-07"]]
    rows, study = calls["queued"][0]
    assert study == fr.STUDY
    steps = [r["step"] for r in rows]
    full = [s["step"] for s in studychain.read_chain(ROOT / fr.fullsetadd.SCRIPT)]
    night = [s for s in full if s != "probe"]
    assert steps[: len(night)] == night, "the set's chain, its probe left out"
    # The long part's probe stays: the night may be the long fetch's first run, and once its ten
    # requests are complete (or settled) it passes at once.
    assert steps.index("probe-long") == steps.index("long-spx") - 1
    assert steps[len(night) :] == [
        "add-abc-zero",
        "add-abc-eod",
        "add-abc-oi",
        "add-abc-near",
        "add-abc-mid",
    ]
    assert len(steps) == len(set(steps)), "each fetch once a night: no repeat passes"
    assert {r["study"] for r in rows} == {fr.STUDY} and {r["priority"] for r in rows} == {10}
    assert {r["args"]["to"] for r in rows if r["kind"] == "fetch-sessions"} == {"2026-12-07"}
    assert rows[0]["after"] is None and all(
        r["after"] == f"{fr.STUDY}/{p['step']}" for p, r in zip(rows, rows[1:], strict=False)
    )
    added = next(r for r in rows if r["step"] == "add-abc-zero")
    assert added["args"]["from"] == "2026-06-01" and added["args"]["store_tag"] == "added"
    assert all(Path(r["args"]["requests"]).parent == tmp / "fullset" for r in rows if "requests" in r["args"])
    assert out["queued"] == list(range(100, 100 + len(rows)))
    assert json.loads((tmp / "state.json").read_text(encoding="utf-8")) == {"through": "2026-12-07"}


def test_a_monday_refresh_runs_through_friday(setup):
    go, calls, _, _ = setup
    assert go(today=date(2026, 12, 7))["through"] == "2026-12-04"


def test_the_nightly_rows_are_the_queues_quiet_study():
    assert fr.STUDY in rq.QUIET_STUDIES


def _vendor_off(q, t):
    return {"feature": lambda: {"available": False, "reasons": ["the licence ended"]}}


def _no_set(q, t):
    (t / "fullset" / "paths.json").unlink()
    return {}


def _set_row(status, step):
    def change(q, t):
        q["fullset"].append(_row(1, step, status, study="fullset"))
        return {}

    return change


def _refresh_running(q, t):
    q[fr.STUDY].append(_row(2, "zero-spx", "running"))
    return {}


def _refresh_waiting(q, t):
    q[fr.STUDY].extend([_row(2, "zero-spx", "done"), _row(3, "zero-qqq", "queued", f"{fr.STUDY}/zero-spx")])
    return {}


def _running_beside_a_held_row(q, t):
    q[fr.STUDY].extend(
        [
            _row(2, "zero-spx", "failed"),
            _row(3, "zero-qqq", "queued", f"{fr.STUDY}/zero-spx"),
            _row(4, "near-spx", "running"),
        ]
    )
    return {}


def _same_session(q, t):
    (t / "state.json").write_text('{"through": "2026-12-07"}', encoding="utf-8")
    return {}


@pytest.mark.parametrize(
    "why, change",
    [
        ("vendor", _vendor_off),
        ("no full set", _no_set),
        ("fullset/add-abc-near is queued", _set_row("queued", "add-abc-near")),
        ("fullset/near-spx is running", _set_row("running", "near-spx")),
        ("still running", _refresh_running),
        ("still running", _running_beside_a_held_row),
        ("still queued", _refresh_waiting),
        ("already queued", _same_session),
    ],
)
def test_nothing_is_queued_when(setup, why, change):
    go, calls, queue, tmp = setup
    out = go(**change(queue, tmp))
    assert out["ok"] and out["queued"] == [] and why in out["skipped"]
    assert calls["plan"] == [] and calls["queued"] == [] and calls["cancelled"] == []


def test_a_night_held_behind_a_failure_is_cancelled_and_queued_again(setup):
    go, calls, queue, tmp = setup
    (tmp / "state.json").write_text('{"through": "2026-12-07"}', encoding="utf-8")
    queue[fr.STUDY].extend(
        [
            _row(1, "zero-spx", "done"),
            _row(2, "zero-spx", "failed"),  # the newest by that name is the one the queue reads
            _row(3, "zero-qqq", "queued", f"{fr.STUDY}/zero-spx"),
            _row(4, "zero-xsp", "queued", f"{fr.STUDY}/zero-qqq"),
        ]
    )
    out = go()
    assert out["ok"] and out["cancelled"] == [3, 4] and calls["cancelled"] == [3, 4]
    assert len(calls["queued"]) == 1, "the same session queued again, since the last try can never run"


def test_a_held_row_that_started_before_its_cancel_skips_the_night(setup):
    go, calls, queue, _ = setup
    queue[fr.STUDY].extend(
        [_row(2, "zero-spx", "failed"), _row(3, "zero-qqq", "queued", f"{fr.STUDY}/zero-spx")]
    )
    out = go(cancel=lambda task: {"ok": False, "error": f"task {task} started just now"})
    assert out["ok"] and "could not be cancelled: task 3 started just now" in out["skipped"]
    assert calls["plan"] == [] and calls["queued"] == []


def test_the_checks_read_past_the_queues_default_200_rows(setup):
    go, calls, queue, _ = setup
    old = [_row(i, f"step-{i}", "done", study="fullset") for i in range(300, 50, -1)]
    queue["fullset"].extend([*old, _row(10, "near-spx", "queued", study="fullset")])
    assert "fullset/near-spx is queued" in go()["skipped"]


def test_a_row_waiting_on_an_older_done_row_of_its_name_is_held_when_the_newest_failed():
    rows = [_row(1, "a", "done"), _row(5, "a", "failed"), _row(6, "b", "queued", f"{fr.STUDY}/a")]
    assert fr.held(rows)
    assert not fr.held([_row(1, "a", "failed"), _row(6, "b", "running", f"{fr.STUDY}/a")])
    assert not fr.held(
        [_row(1, "a", "failed"), _row(5, "a", "done"), _row(6, "b", "queued", f"{fr.STUDY}/a")]
    )


@pytest.mark.parametrize("answer", [None, {}, {"through": "2026-12-04"}])
def test_a_plan_that_fails_or_plans_another_session_queues_nothing(setup, answer):
    go, calls, _, tmp = setup
    out = go(plan=lambda args: answer)
    assert not out["ok"] and "could not be planned" in out["error"]
    assert calls["queued"] == [] and not (tmp / "state.json").exists()


def test_a_refused_chain_is_an_error_and_the_session_stays_unqueued(setup):
    go, calls, _, tmp = setup

    def refuse(rows, study):
        raise rq.Refused("already queued or running: fullset-refresh/zero-spx")

    out = go(queue_rows=refuse)
    assert not out["ok"] and "already queued" in out["error"]
    assert not (tmp / "state.json").exists()


# --------------------------------------------------------------------------- wiring
def test_the_job_runs_each_trading_morning_with_the_queue_and_can_be_switched_off():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.orchestrator import config as cfgmod
    from cherrypick.orchestrator import jobspec

    assert cfgmod.research_queue_settings({})["fullset_refresh"] == {"enabled": True, "at": "06:00"}
    now = datetime(2026, 12, 8, 4, 0, tzinfo=ZoneInfo("America/New_York"))
    for cfg, enabled in (
        ({}, True),
        ({"research_queue": {"fullset_refresh": {"enabled": False}}}, False),
        ({"research_queue": {"enabled": False}}, False),
    ):
        jobs, _ = jobspec.derive_jobs(cfg, pythonw="pythonw", launcher="run.py", now=now, pipelines=False)
        job = next(j for j in jobs if j.id == "fullset-refresh")
        assert job.enabled is enabled and job.argv[-1] == "fullset-refresh"
        assert job.kind == jobspec.KIND_DAILY and job.at_et == "06:00" and job.trading_days_only
        assert job.catchup_minutes == 12 * 60, "a late run plans through the same session"
    assert jobspec.RETRY_ON_FAILURE["fullset-refresh"] == 1


def test_the_verb_says_what_it_did_and_fails_when_it_could_not(monkeypatch, capsys):
    from types import SimpleNamespace

    from cherrypick import cli

    monkeypatch.setattr(fr, "run", lambda: {"ok": True, "queued": [], "skipped": "no full set"})
    cli.cmd_fullset_refresh({}, SimpleNamespace())
    assert json.loads(capsys.readouterr().out)["skipped"] == "no full set"
    monkeypatch.setattr(fr, "run", lambda: {"ok": False, "error": "could not be planned"})
    with pytest.raises(SystemExit) as exit_:
        cli.cmd_fullset_refresh({}, SimpleNamespace())
    assert exit_.value.code == 1


NO_KEY = {"available": False, "reasons": ["no vendor key in the keyring"]}


def _state(tmp):
    return json.loads((tmp / "state.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "before, after",
    [
        ('{"through": "2026-12-04"}', {"through": "2026-12-04", "no_key": "2026-12-08"}),
        (None, {"no_key": "2026-12-08"}),
    ],
)
def test_a_night_skipped_for_want_of_the_vendor_key_is_recorded_beside_the_last_session(setup, before, after):
    go, calls, _, tmp = setup
    if before:
        (tmp / "state.json").write_text(before, encoding="utf-8")
    out = go(feature=lambda: NO_KEY)
    assert out["ok"] and out["queued"] == [] and "no vendor key in the keyring" in out["skipped"]
    assert _state(tmp) == after, "the last session is kept when there is one"
    assert calls["plan"] == [] and calls["queued"] == []


def test_a_licence_or_data_skip_is_not_a_key_skip(setup):
    go, _, _, tmp = setup
    go(feature=lambda: {"available": False, "reasons": ["vendor licence ended", "no vendor data"]})
    assert not (tmp / "state.json").exists()


def test_a_night_that_finds_the_key_again_clears_the_record_even_when_it_queues_nothing(setup):
    go, calls, queue, tmp = setup
    go(feature=lambda: NO_KEY)
    (tmp / "state.json").write_text('{"through": "2026-12-04", "no_key": "2026-12-08"}', encoding="utf-8")
    queue[fr.STUDY].append(
        _row(2, "zero-spx", "running")
    )  # the gate passes, then a row at work skips the night
    out = go(today=date(2026, 12, 9))
    assert "still running" in out["skipped"] and calls["queued"] == []
    assert _state(tmp) == {"through": "2026-12-04"}
    queue[fr.STUDY].clear()
    go(today=date(2026, 12, 9))
    assert _state(tmp) == {"through": "2026-12-08"}, "a night that queues replaces the whole record"


def test_a_night_skipped_for_another_reason_after_a_key_skip_clears_the_record(setup):
    go, _, _, tmp = setup
    (tmp / "state.json").write_text('{"through": "2026-12-04", "no_key": "2026-12-08"}', encoding="utf-8")
    go(today=date(2026, 12, 9), feature=lambda: {"available": False, "reasons": ["vendor key not checked"]})
    assert _state(tmp) == {"through": "2026-12-04"}, (
        "the finding must not blame a key the gate no longer names"
    )


def test_a_record_that_cannot_be_written_does_not_fail_the_night(setup, monkeypatch):
    """The record is advisory: a locked or full state folder must not turn a clean skip into a crash."""
    go, _, _, _ = setup

    def refuse(path, payload, **kw):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(fr.jsonio, "write_json_atomic", refuse)
    out = go(feature=lambda: NO_KEY)
    assert out["ok"] and out["queued"] == [] and "no vendor key" in out["skipped"]


def test_the_refresh_leaves_out_a_step_the_chain_marks_once_and_drops_every_repeat():
    chain = [
        {"step": "setup", "kind": "fetch-chains", "task_args": {}, "once": True},
        {"step": "fetch", "kind": "fetch-chains", "task_args": {}, "repeat": 2},
    ]
    assert fr._once(chain) == [
        {"step": "fetch", "kind": "fetch-chains", "task_args": {}, "priority": fr.PRIORITY}
    ]


def test_the_night_prunes_the_refreshs_own_finished_rows_older_than_two_weeks(setup):
    go, calls, _, _ = setup
    out = go(prune=lambda study, before: calls["pruned"].append((study, before)) or 4)
    assert calls["pruned"] == [(fr.STUDY, "2026-11-24")], "two weeks before the 8th"
    assert out["ok"] and out["pruned"] == 4


def test_a_night_that_queues_nothing_still_prunes_and_a_failed_prune_does_not_fail_the_night(setup):
    import sqlite3

    go, calls, _, _ = setup
    out = go(feature=lambda: {"available": False, "reasons": ["vendor licence ended"]},
             prune=lambda study, before: calls["pruned"].append(study) or 0)  # fmt: skip
    assert calls["pruned"] == [fr.STUDY] and out["ok"] and out["queued"] == []

    def locked(study, before):
        raise sqlite3.OperationalError("database is locked")

    out = go(prune=locked)
    assert out["ok"] and out["queued"], "the night is queued all the same"


def test_the_nightly_job_prunes_the_real_queue_by_default(tmp_path, monkeypatch):
    """No stub: `run` reaches `researchqueue.prune_done` on the queue file the runner uses."""
    db = tmp_path / "q.db"
    monkeypatch.setattr(rq, "db_path", lambda: db)
    with rq.connect(db) as conn:
        for step, status, day in (
            ("a", "done", "2026-11-01"),
            ("a", "done", "2026-11-02"),
            ("b", "failed", "2026-11-01"),
        ):
            conn.execute(
                "INSERT INTO tasks (study, step, kind, args, status, created_at, finished_at)"
                " VALUES (?, ?, 'fetch-chains', '{}', ?, ?, ?)",
                (fr.STUDY, step, status, f"{day}T05:00:00", f"{day}T06:00:00"),
            )
    out = fr.run(today=TUESDAY, feature=lambda: {"available": False, "reasons": ["vendor licence ended"]},
                 state=tmp_path / "state.json")  # fmt: skip
    assert out["ok"] and out["queued"] == []
    assert [(r["step"], r["status"]) for r in rq.rows(db)] == [("b", "failed"), ("a", "done")], (
        "the older done row of `a` went; its newest done row and the failed row stay"
    )


@pytest.mark.parametrize(
    "error", [PermissionError(5, "Access is denied"), FileNotFoundError("no queue folder")]
)
def test_a_prune_that_cannot_reach_the_queue_folder_does_not_fail_the_night(setup, error):
    go, _, _, _ = setup

    def unreachable(study, before):
        raise error

    out = go(prune=unreachable)
    assert out["ok"] and out["queued"]

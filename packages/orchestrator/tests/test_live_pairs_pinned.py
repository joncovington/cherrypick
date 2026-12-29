"""The supervisor's jobs for the live accounts that trade real money, pinned before other brokers are
added beside them: the main login's and a further tastytrade login's, armed and not. Every expected
value is written out. A change that adds a broker must leave this file passing as it stands."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone

import pytest

from cherrypick.orchestrator import config as cfgmod
from cherrypick.orchestrator import jobspec

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)  # 10:00 ET, a trading day
SUITE = {
    "broker": {"logins": [{"name": "margin"}]},
    "modules": {
        "meic": {
            "enabled": True,
            "path": ".",
            "live": {
                "task_name": "cherrypick-meic-live-loop",
                "status_argv": ["-m", "cherrypick.meic.live_loop", "--status"],
            },
            "paper": {
                "fee_reconcile_at": "17:15",
                "fee_reconcile_argv": ["-m", "cherrypick.meic.fee_reconcile", "--apply"],
            },
        }
    },
}
TICK = ("pythonw", "-m", "cherrypick.meic.live_loop", "--once", "--live")
FEES = ("pythonw", "-m", "cherrypick.meic.fee_reconcile", "--apply")
MARGIN = ("--login", "margin")
MANAGING = {
    "kind": "interval",
    "interval_seconds": 60,
    "window_start": "09:30",
    "window_end": "17:30",
    "trading_days_only": True,
    "enabled_reason": "not armed (no arm record); managing what the live book holds",
    "tags": ("live",),
    "backoff_cap_seconds": 60,
}
NIGHTLY = {
    "kind": "daily",
    "at_et": "17:15",
    "trading_days_only": True,
    "catchup_minutes": 480,
    "tags": ("network",),
}
FEE_JOBS = {
    "meic-fee-reconcile": {"argv": FEES, **NIGHTLY},
    "meic-fee-reconcile.margin": {"argv": (*FEES, *MARGIN), **NIGHTLY},
}
UNARMED = {
    "meic-live": {"argv": TICK, **MANAGING},
    "meic-live.margin": {"argv": (*TICK, *MARGIN), **MANAGING},
    **FEE_JOBS,
}
MARGIN_ARMED = {
    "meic-live": {"argv": TICK, **MANAGING},
    "meic-live.margin": {
        "argv": (*TICK, *MARGIN),
        "kind": "interval",
        "interval_seconds": 60,
        "enabled_reason": "armed for 2026-11-11",
        "tags": ("live",),
        "backoff_cap_seconds": 60,
    },
    **FEE_JOBS,
}


def _live_jobs(arm_records) -> dict:
    jobs, errors = jobspec.derive_jobs(
        SUITE,
        pythonw="pythonw",
        launcher="run.py",
        now=NOW,
        arm_records=arm_records,
        pipelines=False,
        live_accounts={"meic": ["margin"]},
    )
    assert not {k: v for k, v in errors.items() if "meic" in k}, errors
    default = {f.name: f.default for f in dataclasses.fields(jobspec.JobSpec)}
    out = {}
    for job in jobs:
        if job.id.startswith(("meic-live", "meic-fee-reconcile")):
            spec = {f.name: getattr(job, f.name) for f in dataclasses.fields(job)}
            out[job.id] = {k: v for k, v in spec.items() if k not in ("id", "cwd") and v != default[k]}
    return out


def test_unarmed_both_accounts_manage_in_the_session_window():
    assert _live_jobs({}) == UNARMED


def test_armed_each_account_ticks_on_its_own_record():
    assert _live_jobs({"meic.margin": {"date": "2026-11-11"}}) == MARGIN_ARMED


def test_which_further_accounts_the_suite_sees(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    (tmp_path / "config").mkdir()
    doc = {"live_accounts": {"margin": {"enabled": True}, "other": {"enabled": True}, "_note": "x"}}
    (tmp_path / "config" / "meic.json").write_text(json.dumps(doc), encoding="utf-8")
    assert cfgmod.live_accounts(SUITE, "meic") == ["margin"]
    assert cfgmod.live_accounts({"modules": SUITE["modules"]}, "meic") == []


LADDER = {
    "modules": {
        "ladder": {
            "enabled": True,
            "path": ".",
            "live": {
                "task_name": "cherrypick-ladder-live-loop",
                "tick_argv": ["-m", "cherrypick.ladder.live_loop", "--once"],
                "disarm_time": "20:00",
            },
        }
    }
}
LADDER_TICK = {
    "argv": ("pythonw", "-m", "cherrypick.ladder.live_loop", "--once"),
    "kind": "interval",
    "interval_seconds": 60,
    "tags": ("live",),
    "backoff_cap_seconds": 60,
}


@pytest.mark.parametrize(
    ("record", "want"),
    [
        (None, {"enabled": False, "enabled_reason": "not armed (no arm record)"}),
        ({"date": "2026-11-11"}, {"enabled_reason": "armed for 2026-11-11"}),
        (
            {"date": "2026-11-02", "persists": True},
            {
                "enabled_reason": "standing arm since 2026-11-02",
                "trading_days_only": True,
                "window_start": "08:00",
                "window_end": "20:30",
            },
        ),
    ],
)
def test_the_ladder_s_live_job(record, want):
    jobs, errors = jobspec.derive_jobs(
        LADDER,
        pythonw="pythonw",
        launcher="run.py",
        now=NOW,
        arm_records={"ladder": record} if record else {},
        pipelines=False,
        live_accounts={},
    )
    assert not {k for k in errors if "ladder" in k}
    default = {f.name: f.default for f in dataclasses.fields(jobspec.JobSpec)}
    [job] = [j for j in jobs if j.id.startswith("ladder-live")]
    spec = {f.name: getattr(job, f.name) for f in dataclasses.fields(job)}
    got = {k: v for k, v in spec.items() if k not in ("id", "cwd") and v != default[k]}
    assert job.id == "ladder-live" and got == {**LADDER_TICK, **want}
